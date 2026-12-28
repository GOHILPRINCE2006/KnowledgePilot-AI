from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from sqlalchemy.orm import Session

from app.api.deps import get_current_org_context, get_current_user
from app.core.config import get_settings
from app.db.session import get_db
from app.models.user import User
from app.schemas.invitation import (
    InvitationAcceptRequest,
    InvitationAcceptResponse,
    InvitationPreviewResponse,
)
from app.schemas.organization import OrganizationMembershipRead
from app.schemas.user import UserRead
from app.services.invitation import (
    accept_invitation,
    get_invitation_preview,
    InvitationAlreadyAcceptedError,
    InvitationExpiredError,
    InvitationNotFoundError,
    InvitationRevokedError,
    OnboardingDetailsRequiredError,
    PasswordPolicyError,
)
from app.services.organization import (
    MembershipAlreadyExistsError,
    OrganizationAccountInactiveError,
    OrganizationNotFoundError,
    OrganizationRoleForbiddenError,
    OrganizationSuspendedError,
)


class InvitationRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def handle(request: Request) -> Response:
            try:
                response = await handler(request)
            except RequestValidationError:
                # Do not echo rejected tokens, passwords or request bodies.
                raise HTTPException(422, "Invalid invitation details.") from None
            response.headers["Cache-Control"] = "no-store"
            return response

        return handle


router = APIRouter(prefix="/invitations", tags=["invitations"], route_class=InvitationRoute)


def _recipient(request: Request, db: Session = Depends(get_db)) -> User | None:
    settings = get_settings()
    if request.cookies.get(settings.org_auth_cookie_name):
        return get_current_org_context(request, db).user
    if request.cookies.get(settings.auth_cookie_name):
        return get_current_user(request, db)
    return None


@router.get("/{token}", response_model=InvitationPreviewResponse)
def preview_invitation(
    token: str,
    db: Session = Depends(get_db),
) -> InvitationPreviewResponse:
    """Preview an invitation link without consuming the token or exposing hashes."""
    try:
        invitation, organization, requires_account_setup = get_invitation_preview(
            db, token=token
        )
    except InvitationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    return InvitationPreviewResponse(
        organization_name=organization.name,
        department_name=invitation.department_name,
        organization_slug=organization.slug,
        email=invitation.email,
        role=invitation.role,
        status=invitation.status,
        expires_at=invitation.expires_at,
        requires_account_setup=requires_account_setup,
    )


@router.post("/preview", response_model=InvitationPreviewResponse)
def preview_by_body(
    token: str = Body(embed=True, min_length=20, max_length=256),
    db: Session = Depends(get_db),
) -> InvitationPreviewResponse:
    """Keep invitation secrets out of API URLs; retain the original GET for compatibility."""
    return preview_invitation(token, db)


@router.post("/accept", response_model=InvitationAcceptResponse)
def accept_organization_invitation(
    payload: InvitationAcceptRequest,
    recipient: User | None = Depends(_recipient),
    db: Session = Depends(get_db),
) -> InvitationAcceptResponse:
    """Accept an organization invitation (new user onboarding or existing user join)."""
    try:
        user, membership, created_new_account = accept_invitation(
            db,
            token=payload.token,
            recipient=recipient,
            full_name=payload.full_name,
            password=payload.password,
        )
    except InvitationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except InvitationAlreadyAcceptedError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except (InvitationExpiredError, InvitationRevokedError) as exc:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail=str(exc),
        ) from exc
    except OrganizationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except (OrganizationSuspendedError, OrganizationAccountInactiveError, OrganizationRoleForbiddenError) as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except MembershipAlreadyExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except (OnboardingDetailsRequiredError, PasswordPolicyError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    return InvitationAcceptResponse(
        message="Invitation accepted successfully",
        created_new_account=created_new_account,
        user=UserRead.model_validate(user),
        membership=OrganizationMembershipRead.model_validate(membership),
    )
