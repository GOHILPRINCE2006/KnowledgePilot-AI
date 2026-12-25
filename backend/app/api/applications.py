import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from sqlalchemy.orm import Session

from app.api.deps import require_platform_admin
from app.db.session import get_db
from app.models.application import ApplicationStatus
from app.models.user import User
from app.schemas.application import (
    ApplicationCreate, ApplicationDetail, ApplicationList, ApplicationRead,
    OwnerActivationRequest, ReviewRequest, SubmissionRead,
)
from app.schemas.user import MessageResponse
from app.services import application as service
from app.services.invitation import PasswordPolicyError
from app.services.organization import OrganizationSlugAlreadyExistsError


class ApplicationRoute(APIRoute):
    """Keep input values (especially passwords and tokens) out of validation responses."""

    def get_route_handler(self):
        handler = super().get_route_handler()

        async def handle(request: Request) -> Response:
            try:
                return await handler(request)
            except RequestValidationError as exc:
                errors = [
                    {"loc": err["loc"], "type": err["type"], "msg": "Invalid or missing field."}
                    for err in exc.errors()
                ]
                raise HTTPException(422, detail=errors) from None
            except service.ApplicationNotFound as exc:
                raise HTTPException(404, detail=str(exc)) from None
            except (service.ApplicationConflict, OrganizationSlugAlreadyExistsError) as exc:
                raise HTTPException(409, detail=str(exc)) from None
            except service.InvalidActivation:
                raise HTTPException(410, detail="Activation link is invalid or no longer available.") from None
            except service.ActivationDenied as exc:
                raise HTTPException(403, detail=str(exc)) from None
            except PasswordPolicyError as exc:
                raise HTTPException(422, detail=str(exc)) from None

        return handle


router = APIRouter(tags=["organization applications"], route_class=ApplicationRoute)
platform = APIRouter(prefix="/platform/organization-applications", route_class=ApplicationRoute)


@router.post("/organization-applications", status_code=201)
def submit_application(payload: ApplicationCreate, db: Session = Depends(get_db)) -> SubmissionRead:
    application = service.submit_application(db, payload)
    return SubmissionRead(id=application.id, status=application.status)


@platform.get("")
def list_applications(
    status: ApplicationStatus | None = Query(None),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    reviewer: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> ApplicationList:
    items, total = service.list_applications(db, status, limit, offset)
    return ApplicationList(items=[ApplicationRead.model_validate(item) for item in items],
                           total=total, limit=limit, offset=offset)


@platform.get("/{application_id}")
def application_detail(
    application_id: uuid.UUID,
    reviewer: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> ApplicationDetail:
    detail = ApplicationDetail.model_validate(service.get_application(db, application_id))
    activation = service.current_activation(db, application_id)
    if activation:
        detail.email_status = activation.email_status
        detail.email_sent_at = activation.email_sent_at
        detail.activated_at = activation.used_at
    return detail


@platform.patch("/{application_id}/decision")
def decide_application(
    application_id: uuid.UUID,
    payload: ReviewRequest,
    background_tasks: BackgroundTasks,
    reviewer: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> ApplicationRead:
    application, delivery = service.review_application(db, application_id, payload, reviewer)
    if delivery:
        background_tasks.add_task(service.deliver_activation, *delivery)
    return ApplicationRead.model_validate(application)


@platform.post("/{application_id}/activation-email/resend", status_code=202)
def resend_activation(
    application_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    reviewer: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> MessageResponse:
    delivery = service.resend_activation(db, application_id)
    background_tasks.add_task(service.deliver_activation, *delivery)
    return MessageResponse(message="Activation email scheduled.")


@router.post("/owner-activations/activate")
def activate_owner(
    payload: OwnerActivationRequest, db: Session = Depends(get_db)
) -> MessageResponse:
    service.activate_owner(
        db, payload.token.get_secret_value(),
        payload.password.get_secret_value() if payload.password else None,
    )
    return MessageResponse(message="Owner membership activated. Sign in to your workspace.")


router.include_router(platform)
