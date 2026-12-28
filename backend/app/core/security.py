import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from jwt import InvalidTokenError

from app.core.config import get_settings
from app.models.organization import OrganizationRole
from app.models.user import PlatformRole

PASSWORD_MIN_LENGTH = 8
PASSWORD_MAX_LENGTH = 128

_password_hasher = PasswordHasher()
# Used to keep login response timing consistent when an email does not exist.
_DUMMY_HASH = _password_hasher.hash("KnowledgePilotDummyTimingCheck!2026")


def validate_password_strength(password: str) -> str:
    """Validate password length and non-whitespace rules."""
    if not password or not password.strip():
        raise ValueError("Password cannot be empty or whitespace.")
    if len(password) < PASSWORD_MIN_LENGTH:
        raise ValueError(
            f"Password must be at least {PASSWORD_MIN_LENGTH} characters long."
        )
    if len(password) > PASSWORD_MAX_LENGTH:
        raise ValueError(
            f"Password must not exceed {PASSWORD_MAX_LENGTH} characters."
        )
    return password


def hash_password(password: str) -> str:
    """Validate and hash a password using Argon2id."""
    validated = validate_password_strength(password)
    return _password_hasher.hash(validated)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored Argon2 hash."""
    if not plain_password or not password_hash:
        return False
    try:
        return _password_hasher.verify(password_hash, plain_password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def dummy_verify_password(plain_password: str) -> None:
    """Perform a dummy Argon2 verification for timing consistency."""
    verify_password(plain_password, _DUMMY_HASH)


def _get_jwt_secret() -> str:
    secret = get_settings().jwt_secret_key
    if not secret or len(secret) < 32:
        raise RuntimeError(
            "JWT_SECRET_KEY must be configured with at least 32 characters."
        )
    return secret


def create_access_token(
    *,
    subject: str,
    role: PlatformRole,
    session_version: int = 0,
    expires_delta: timedelta | None = None,
) -> str:
    """Create a signed JWT access token for a platform user."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(minutes=settings.jwt_expire_minutes))
    payload: dict[str, Any] = {
        "sub": subject,
        "role": role.value,
        "type": "access",
        "sv": session_version,
        "iat": now,
        "exp": expire,
    }
    return jwt.encode(
        payload,
        _get_jwt_secret(),
        algorithm=settings.jwt_algorithm,
    )


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and validate a signed JWT access token."""
    settings = get_settings()
    payload = jwt.decode(
        token,
        _get_jwt_secret(),
        algorithms=[settings.jwt_algorithm],
        options={"require": ["sub", "role", "type", "exp"]},
    )
    if payload.get("type") != "access":
        raise InvalidTokenError("Invalid token type.")
    return payload


def create_org_access_token(
    *,
    subject: str,
    organization_id: str,
    role: OrganizationRole,
    session_version: int = 0,
    expires_delta: timedelta | None = None,
) -> str:
    """Create a signed JWT access token scoped to an organization user session."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(minutes=settings.jwt_expire_minutes))
    payload: dict[str, Any] = {
        "sub": subject,
        "org_id": organization_id,
        "role": role.value,
        "type": "org_access",
        "sv": session_version,
        "iat": now,
        "exp": expire,
    }
    return jwt.encode(
        payload,
        _get_jwt_secret(),
        algorithm=settings.jwt_algorithm,
    )


def decode_org_access_token(token: str) -> dict[str, Any]:
    """Decode and validate a signed JWT access token for an organization user."""
    settings = get_settings()
    payload = jwt.decode(
        token,
        _get_jwt_secret(),
        algorithms=[settings.jwt_algorithm],
        options={"require": ["sub", "org_id", "role", "type", "exp"]},
    )
    if payload.get("type") != "org_access":
        raise InvalidTokenError("Invalid token type.")
    return payload


def hash_invitation_token(token: str) -> str:
    """Return the SHA-256 hex digest for an invitation token."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_invitation_token() -> tuple[str, str]:
    """Generate a cryptographically secure invitation token and its SHA-256 hash."""
    plaintext_token = secrets.token_urlsafe(32)
    return plaintext_token, hash_invitation_token(plaintext_token)


def verify_invitation_token(token: str, token_hash: str) -> bool:
    """Verify a plaintext invitation token against its stored hash in constant time."""
    if not token or not token_hash:
        return False
    computed = hash_invitation_token(token)
    return hmac.compare_digest(computed, token_hash)
