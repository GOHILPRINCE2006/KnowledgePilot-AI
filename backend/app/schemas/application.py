import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr, computed_field, field_validator

from app.models.application import ApplicationStatus, EmailStatus
from app.models.user import PlatformRole, normalize_email
from app.schemas.organization_settings import OrganizationSettingsUpdateRequest


class ApplicationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    company_name: str = Field(min_length=2, max_length=150)
    business_email: EmailStr
    website: str | None = Field(None, max_length=255)
    industry: str | None = Field(None, max_length=100)
    company_size: str | None = Field(None, max_length=50)
    country: str | None = Field(None, max_length=100)
    business_address: str | None = Field(None, max_length=500)
    company_description: str | None = Field(None, max_length=1000)
    owner_full_name: str = Field(min_length=2, max_length=150)
    owner_email: EmailStr
    owner_phone: str | None = Field(None, max_length=32)
    owner_designation: str | None = Field(None, max_length=120)

    @field_validator("business_email", "owner_email")
    @classmethod
    def normalize_address(cls, value: str) -> str:
        return normalize_email(value)

    @field_validator("industry", "company_size", "country", "business_address",
                     "company_description", "owner_designation")
    @classmethod
    def optional_text(cls, value: str | None) -> str | None:
        return value or None

    @field_validator("website")
    @classmethod
    def validate_website(cls, value: str | None) -> str | None:
        url = OrganizationSettingsUpdateRequest.validate_website(value)
        if url and len(url) > 255:
            raise ValueError("Website URL is too long.")
        return url

    @field_validator("owner_phone")
    @classmethod
    def validate_phone(cls, value: str | None) -> str | None:
        return OrganizationSettingsUpdateRequest.validate_phone(value)


class SubmissionRead(BaseModel):
    id: uuid.UUID
    status: ApplicationStatus
    message: str = "Application submitted for review."


Decision = Literal["APPROVE", "REJECT"]


class ReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    decision: Decision
    reviewer_note: str | None = Field(None, max_length=1000)


class ApplicationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_name: str
    business_email: str
    website: str | None
    industry: str | None
    company_size: str | None
    country: str | None
    business_address: str | None
    company_description: str | None
    owner_full_name: str
    owner_email: str
    owner_phone: str | None
    owner_designation: str | None
    status: ApplicationStatus
    reviewed_by_id: uuid.UUID | None
    reviewer_platform_role: PlatformRole | None
    reviewed_at: datetime | None
    reviewer_note: str | None
    provisioned_organization_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime

    @computed_field
    @property
    def decision(self) -> Decision | None:
        if self.status == ApplicationStatus.PENDING:
            return None
        return "APPROVE" if self.status == ApplicationStatus.APPROVED else "REJECT"


class ApplicationDetail(ApplicationRead):
    email_status: EmailStatus | None = None
    email_sent_at: datetime | None = None
    activated_at: datetime | None = None


class ApplicationList(BaseModel):
    items: list[ApplicationRead]
    total: int
    limit: int
    offset: int


class OwnerActivationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: SecretStr = Field(min_length=20, max_length=256)
    password: SecretStr | None = Field(None, min_length=1, max_length=128)
