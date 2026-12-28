import re
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.security import validate_password_strength
from app.models.organization import (
    OrganizationRole,
    OrganizationStatus,
    normalize_domain,
    normalize_slug,
)
from app.schemas.user import UserRead

_DOMAIN_RE = re.compile(
    r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    r"(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$"
)


def _validate_optional_slug(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = normalize_slug(value)
    if len(normalized) < 2:
        raise ValueError("Slug must contain at least 2 alphanumeric characters.")
    if len(normalized) > 100:
        raise ValueError("Slug must not exceed 100 characters.")
    return normalized


def _validate_optional_domain(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = normalize_domain(value)
    if not normalized:
        return None
    if not _DOMAIN_RE.match(normalized):
        raise ValueError(
            "Domain must be a valid hostname (for example, acme.com) without protocol or path."
        )
    return normalized


def _validate_optional_text(
    value: str | None, *, max_length: int, field_name: str
) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    if not stripped:
        return None
    if len(stripped) > max_length:
        raise ValueError(f"{field_name} must not exceed {max_length} characters.")
    return stripped


class OrganizationInitialOwnerRequest(BaseModel):
    """Optional initial OWNER account created or attached alongside a new organization."""

    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=2, max_length=150)
    email: EmailStr
    password: str | None = Field(default=None, max_length=128)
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
    def validate_password(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_password_strength(value)


class OrganizationCreateRequest(BaseModel):
    """Payload to create a new tenant organization."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=150)
    slug: str | None = Field(default=None, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    contact_email: EmailStr | None = None
    domain: str | None = Field(default=None, max_length=255)
    initial_owner: OrganizationInitialOwnerRequest | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        stripped = value.strip()
        if len(stripped) < 2:
            raise ValueError("Organization name must be at least 2 characters long.")
        return stripped

    @field_validator("slug")
    @classmethod
    def validate_slug(cls, value: str | None) -> str | None:
        return _validate_optional_slug(value)

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: str | None) -> str | None:
        return _validate_optional_text(value, max_length=1000, field_name="Description")

    @field_validator("domain")
    @classmethod
    def validate_domain(cls, value: str | None) -> str | None:
        return _validate_optional_domain(value)


class OrganizationUpdateRequest(BaseModel):
    """Payload to update organization metadata (status changes are a separate SUPER_ADMIN route)."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=2, max_length=150)
    slug: str | None = Field(default=None, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    contact_email: EmailStr | None = None
    domain: str | None = Field(default=None, max_length=255)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if len(stripped) < 2:
            raise ValueError("Organization name must be at least 2 characters long.")
        return stripped

    @field_validator("slug")
    @classmethod
    def validate_slug(cls, value: str | None) -> str | None:
        return _validate_optional_slug(value)

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: str | None) -> str | None:
        return _validate_optional_text(value, max_length=1000, field_name="Description")

    @field_validator("domain")
    @classmethod
    def validate_domain(cls, value: str | None) -> str | None:
        return _validate_optional_domain(value)


class OrganizationStatusUpdateRequest(BaseModel):
    """Payload for SUPER_ADMIN to activate or suspend an organization."""

    model_config = ConfigDict(extra="forbid")

    status: OrganizationStatus
    reason: str | None = Field(default=None, max_length=500)

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str | None) -> str | None:
        return _validate_optional_text(value, max_length=500, field_name="Reason")


class OrganizationRead(BaseModel):
    """Public representation of an organization."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    description: str | None
    contact_email: EmailStr | None
    domain: str | None
    status: OrganizationStatus
    status_reason: str | None
    created_by_id: uuid.UUID | None
    member_count: int = 0
    created_at: datetime
    updated_at: datetime


class OrganizationListResponse(BaseModel):
    """Paginated list of organizations."""

    items: list[OrganizationRead]
    total: int
    limit: int
    offset: int


class OrganizationMemberCreateRequest(BaseModel):
    """Payload to create or attach a unified user account to an organization."""

    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=2, max_length=150)
    email: EmailStr
    password: str | None = Field(default=None, max_length=128)
    role: OrganizationRole = OrganizationRole.EMPLOYEE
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
    def validate_password(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_password_strength(value)


class OrganizationMemberUpdateRequest(BaseModel):
    """Payload to update an organization membership's role or active status."""

    model_config = ConfigDict(extra="forbid")

    role: OrganizationRole | None = None
    is_active: bool | None = None


class OrganizationMembershipRead(BaseModel):
    """Public representation of an organization membership with nested unified user info."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    user_id: uuid.UUID
    role: OrganizationRole
    managed_department_id: uuid.UUID | None
    has_department_memberships: bool | None = None
    invited_by: uuid.UUID | None
    joined_at: datetime
    is_active: bool
    updated_at: datetime
    user: UserRead


class OrganizationMemberListResponse(BaseModel):
    """Paginated list of organization memberships."""

    items: list[OrganizationMembershipRead]
    total: int
    limit: int
    offset: int


class OrgLoginRequest(BaseModel):
    """Credentials payload for organization user authentication."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)
    organization_slug: str | None = Field(default=None, max_length=100)

    @field_validator("organization_slug")
    @classmethod
    def validate_slug(cls, value: str | None) -> str | None:
        return _validate_optional_slug(value)


class OrgSessionRead(BaseModel):
    """Current authenticated organization user session."""

    user: UserRead
    organization: OrganizationRead
    membership: OrganizationMembershipRead


class OrgAuthResponse(BaseModel):
    """Response returned on successful organization user login."""

    message: str
    user: UserRead
    organization: OrganizationRead
    membership: OrganizationMembershipRead
