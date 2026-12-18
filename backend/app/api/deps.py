import uuid

from fastapi import Depends, HTTPException, Request, status
from jwt import InvalidTokenError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.platform_user import PlatformRole, PlatformUser


def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
) -> PlatformUser:
    """Resolve the currently authenticated platform user from the HTTP-only cookie."""
    settings = get_settings()
    token = request.cookies.get(settings.auth_cookie_name)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )

    try:
        payload = decode_access_token(token)
        user_id = uuid.UUID(str(payload["sub"]))
        token_role = str(payload["role"])
    except (InvalidTokenError, ValueError, KeyError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        ) from exc

    user = db.get(PlatformUser, user_id)
    if user is None or user.platform_role.value != token_role:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )
    return user


def get_current_active_user(
    current_user: PlatformUser = Depends(get_current_user),
) -> PlatformUser:
    """Ensure the authenticated platform user account is active."""
    if not current_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated",
        )
    return current_user


def require_platform_admin(
    current_user: PlatformUser = Depends(get_current_active_user),
) -> PlatformUser:
    """Allow access to active SUPER_ADMIN or ADMIN users."""
    if current_user.platform_role not in {
        PlatformRole.SUPER_ADMIN,
        PlatformRole.ADMIN,
    }:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Platform administrator privileges required",
        )
    return current_user


def require_super_admin(
    current_user: PlatformUser = Depends(get_current_active_user),
) -> PlatformUser:
    """Restrict access strictly to active SUPER_ADMIN users."""
    if current_user.platform_role != PlatformRole.SUPER_ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Super Admin privileges required",
        )
    return current_user
