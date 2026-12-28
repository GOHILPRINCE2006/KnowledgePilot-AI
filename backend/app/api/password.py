from collections.abc import Callable

from argon2.exceptions import HashingError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import OrgContext, get_current_active_user, get_current_org_context
from app.core.config import get_settings
from app.db.session import get_db
from app.models.user import User
from app.schemas.user import MessageResponse, PasswordChangeRequest, PasswordRequirements
from app.services.invitation import PasswordPolicyError
from app.services.password import PasswordChangeRejected, change_password, effective_policy


class PasswordRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def protected(request: Request) -> Response:
            if request.method == "POST":
                headers = request.headers
                # Cookie authentication: block simple cross-origin submissions
                # before parsing. The custom header requires browser preflight.
                if (
                    headers.get("x-kp-password-change") != "1"
                    or headers.get("sec-fetch-site", "same-origin") != "same-origin"
                    or headers.get("origin") not in (
                        None, str(request.base_url).rstrip("/"), get_settings().frontend_base_url
                    )
                ):
                    raise HTTPException(403, "Request not allowed.")
                if headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
                    raise HTTPException(415, "Expected JSON.")
                length = headers.get("content-length", "")
                if not length:
                    raise HTTPException(411, "Content length required.")
                if not length.isdecimal() or len(length) > 5 or int(length) > 8192:
                    raise HTTPException(413, "Invalid request size.")
            try:
                response = await handler(request)
            except RequestValidationError:
                # FastAPI's default 422 includes rejected input, even for SecretStr.
                raise HTTPException(422, "Invalid password fields.") from None
            response.headers["Cache-Control"] = "no-store"
            return response

        return protected


def org_user(context: OrgContext = Depends(get_current_org_context)) -> User:
    return context.user


def password_router(prefix: str, authenticate: Callable[..., User]) -> APIRouter:
    router = APIRouter(prefix=prefix, tags=["auth"], route_class=PasswordRoute)

    @router.get("/password-requirements")
    def requirements(
        user: User = Depends(authenticate), db: Session = Depends(get_db)
    ) -> PasswordRequirements:
        return PasswordRequirements.model_validate(effective_policy(db, user))

    @router.post("/change-password")
    def change_own_password(
        payload: PasswordChangeRequest,
        response: Response,
        user: User = Depends(authenticate),
        db: Session = Depends(get_db),
    ) -> MessageResponse:
        """Change this account's password and revoke all its platform and workspace sessions."""
        try:
            change_password(db, user, payload)
        except PasswordChangeRejected:
            raise HTTPException(400, "Unable to verify the current password.") from None
        except PasswordPolicyError:
            raise HTTPException(422, "Check the new password and confirmation.") from None
        except (SQLAlchemyError, HashingError, UnicodeError):
            db.rollback()
            raise HTTPException(503, "Password change unavailable.") from None

        # The other cookie could belong to a different account. Matching tokens
        # are already invalid server-side, so clear only the initiating cookie.
        settings = get_settings()
        response.delete_cookie(
            key=settings.org_auth_cookie_name if prefix == "/org/auth" else settings.auth_cookie_name,
            path="/", httponly=True, secure=settings.auth_cookie_secure,
            samesite=settings.auth_cookie_samesite,
        )
        return MessageResponse(message="Password changed. Sign in again.")

    return router


router = APIRouter()
router.include_router(password_router("/auth", get_current_active_user))
router.include_router(password_router("/org/auth", org_user))
