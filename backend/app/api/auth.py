from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_active_user
from app.core.config import get_settings
from app.core.security import create_access_token
from app.db.session import get_db
from app.models.platform_user import PlatformUser
from app.schemas.platform_user import (
    AuthResponse,
    LoginRequest,
    MessageResponse,
    PlatformUserRead,
)
from app.services.platform_admin import authenticate_platform_user

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=AuthResponse)
def login(
    payload: LoginRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthResponse:
    """Authenticate a platform administrator and set an HTTP-only JWT cookie."""
    user = authenticate_platform_user(
        db,
        email=payload.email,
        password=payload.password,
    )
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated",
        )

    settings = get_settings()
    token = create_access_token(
        subject=str(user.id),
        role=user.platform_role,
    )
    response.set_cookie(
        key=settings.auth_cookie_name,
        value=token,
        httponly=True,
        samesite=settings.auth_cookie_samesite,
        secure=settings.auth_cookie_secure,
        max_age=settings.jwt_expire_minutes * 60,
        path="/",
    )
    return AuthResponse(
        message="Login successful",
        user=PlatformUserRead.model_validate(user),
    )


@router.post("/logout", response_model=MessageResponse)
def logout(response: Response) -> MessageResponse:
    """Clear the authentication cookie."""
    settings = get_settings()
    response.delete_cookie(
        key=settings.auth_cookie_name,
        path="/",
        httponly=True,
        samesite=settings.auth_cookie_samesite,
        secure=settings.auth_cookie_secure,
    )
    return MessageResponse(message="Logged out successfully")


@router.get("/me", response_model=PlatformUserRead)
def read_current_user(
    current_user: PlatformUser = Depends(get_current_active_user),
) -> PlatformUserRead:
    """Return the currently authenticated active platform user."""
    return PlatformUserRead.model_validate(current_user)
