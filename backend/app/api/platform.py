import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import require_platform_admin, require_super_admin
from app.db.session import get_db
from app.models.platform_user import PlatformUser
from app.schemas.platform_user import (
    AdminCreateRequest,
    AdminStatusUpdateRequest,
    PlatformUserRead,
)
from app.services.platform_admin import (
    EmailAlreadyExistsError,
    PlatformUserNotFoundError,
    RoleOperationForbiddenError,
    create_admin_account,
    list_platform_users,
    update_admin_status,
)

router = APIRouter(prefix="/platform", tags=["platform"])


@router.get("/users", response_model=list[PlatformUserRead])
def get_platform_users(
    _current_admin: PlatformUser = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> list[PlatformUserRead]:
    """List platform users (accessible to SUPER_ADMIN and ADMIN)."""
    users = list_platform_users(db)
    return [PlatformUserRead.model_validate(user) for user in users]


@router.post(
    "/admins",
    response_model=PlatformUserRead,
    status_code=status.HTTP_201_CREATED,
)
def create_admin(
    payload: AdminCreateRequest,
    _current_super_admin: PlatformUser = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> PlatformUserRead:
    """Create a restricted ADMIN account (SUPER_ADMIN only)."""
    try:
        admin_user = create_admin_account(
            db,
            full_name=payload.full_name,
            email=payload.email,
            password=payload.password,
            must_change_password=payload.must_change_password,
        )
    except EmailAlreadyExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    return PlatformUserRead.model_validate(admin_user)


@router.patch("/admins/{admin_id}/status", response_model=PlatformUserRead)
def set_admin_status(
    admin_id: uuid.UUID,
    payload: AdminStatusUpdateRequest,
    _current_super_admin: PlatformUser = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> PlatformUserRead:
    """Activate or deactivate an ADMIN account (SUPER_ADMIN only)."""
    try:
        updated_user = update_admin_status(
            db,
            admin_id=admin_id,
            is_active=payload.is_active,
        )
    except PlatformUserNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except RoleOperationForbiddenError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc

    return PlatformUserRead.model_validate(updated_user)


@router.get("/organizations")
def get_platform_organizations(
    _current_admin: PlatformUser = Depends(require_platform_admin),
) -> None:
    """Deferred until organization management is implemented."""
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail="Organization management is not yet implemented; deferred to a future task.",
    )


@router.get("/activity")
def get_platform_activity(
    _current_admin: PlatformUser = Depends(require_platform_admin),
) -> None:
    """Deferred until platform audit logging is implemented."""
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail="Platform activity logging is not yet implemented; deferred to a future task.",
    )
