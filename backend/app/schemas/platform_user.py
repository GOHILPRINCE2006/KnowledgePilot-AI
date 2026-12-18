import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.security import validate_password_strength
from app.models.platform_user import PlatformRole


class LoginRequest(BaseModel):
    """Credentials payload for platform authentication."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class PlatformUserRead(BaseModel):
    """Public representation of a platform user (never includes password hashes)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    full_name: str
    email: EmailStr
    platform_role: PlatformRole
    is_active: bool
    is_verified: bool
    must_change_password: bool
    created_at: datetime
    updated_at: datetime


class AuthResponse(BaseModel):
    """Response returned on successful authentication."""

    message: str
    user: PlatformUserRead


class MessageResponse(BaseModel):
    """Simple status message response."""

    message: str


class AdminCreateRequest(BaseModel):
    """Payload for SUPER_ADMIN to create a new ADMIN account."""

    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=2, max_length=150)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    must_change_password: bool = True

    @field_validator("full_name")
    @classmethod
    def validate_full_name(cls, value: str) -> str:
        stripped = value.strip()
        if len(stripped) < 2:
            raise ValueError("Full name must be at least 2 non-whitespace characters.")
        return stripped

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        return validate_password_strength(value)


class AdminStatusUpdateRequest(BaseModel):
    """Payload for SUPER_ADMIN to activate or deactivate an ADMIN account."""

    model_config = ConfigDict(extra="forbid")

    is_active: bool
