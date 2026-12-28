import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.models.organization import OrganizationRole
from app.models.organization_invitation import InvitationStatus
from app.schemas.organization import OrganizationMembershipRead
from app.schemas.user import UserRead


class InvitationCreateRequest(BaseModel):
    """Payload for an organization Owner or Manager to invite a user by email."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    role: OrganizationRole = OrganizationRole.EMPLOYEE
    department_id: uuid.UUID | None = None


class InvitationRead(BaseModel):
    """Public representation of an invitation (never exposes token hashes)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    department_id: uuid.UUID | None
    department_name: str | None
    email: EmailStr
    role: OrganizationRole
    invited_by: uuid.UUID | None
    status: InvitationStatus
    expires_at: datetime
    accepted_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime
    updated_at: datetime


class InvitationListResponse(BaseModel):
    """Paginated list of organization invitations."""

    items: list[InvitationRead]
    total: int
    limit: int
    offset: int


class InvitationPreviewResponse(BaseModel):
    """Public metadata returned when a recipient opens an invitation link."""

    organization_name: str
    department_name: str | None
    organization_slug: str
    email: EmailStr
    role: OrganizationRole
    status: InvitationStatus
    expires_at: datetime
    requires_account_setup: bool


class InvitationAcceptRequest(BaseModel):
    """Payload for accepting an organization invitation."""

    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=20, max_length=256)
    full_name: str | None = Field(default=None, max_length=150)
    password: str | None = Field(default=None, max_length=128)

    @field_validator("token")
    @classmethod
    def validate_token(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Invitation token cannot be empty.")
        return stripped

    @field_validator("full_name")
    @classmethod
    def validate_full_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            return None
        if len(stripped) < 2:
            raise ValueError("Full name must be at least 2 characters long.")
        return stripped


class InvitationAcceptResponse(BaseModel):
    """Response returned after an invitation is successfully accepted."""

    message: str
    created_new_account: bool
    user: UserRead
    membership: OrganizationMembershipRead
