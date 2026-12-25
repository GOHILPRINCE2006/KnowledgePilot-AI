import uuid
from datetime import datetime
from enum import StrEnum

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ENUM
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.user import PlatformRole


class ApplicationStatus(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class EmailStatus(StrEnum):
    PENDING = "PENDING"
    SENT = "SENT"
    FAILED = "FAILED"


class OrganizationApplication(Base):
    __tablename__ = "organization_applications"
    __table_args__ = (
        sa.CheckConstraint("company_email = lower(company_email)", name="ck_org_apps_company_email_lowercase"),
        sa.CheckConstraint("owner_email = lower(owner_email)", name="ck_org_apps_owner_email_lowercase"),
        sa.Index("uq_org_apps_pending_company_email", "company_email", unique=True,
                 postgresql_where=sa.text("status = 'PENDING'")),
        sa.Index("uq_org_apps_pending_owner_email", "owner_email", unique=True,
                 postgresql_where=sa.text("status = 'PENDING'")),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    company_name: Mapped[str] = mapped_column("organization_name", sa.String(150))
    business_email: Mapped[str] = mapped_column("company_email", sa.String(320), index=True)
    website: Mapped[str | None] = mapped_column(sa.String(255))
    industry: Mapped[str | None] = mapped_column(sa.String(100))
    company_size: Mapped[str | None] = mapped_column(sa.String(50))
    country: Mapped[str | None] = mapped_column(sa.String(100))
    business_address: Mapped[str | None] = mapped_column(sa.String(500))
    company_description: Mapped[str | None] = mapped_column("organization_description", sa.Text)
    owner_full_name: Mapped[str] = mapped_column(sa.String(150))
    owner_email: Mapped[str] = mapped_column(sa.String(320), index=True)
    owner_phone: Mapped[str | None] = mapped_column("owner_contact_number", sa.String(32))
    owner_designation: Mapped[str | None] = mapped_column("owner_job_title", sa.String(120))
    status: Mapped[ApplicationStatus] = mapped_column(
        sa.Enum(ApplicationStatus, name="organization_application_status_enum"),
        server_default="PENDING", index=True,
    )
    reviewed_by_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("users.id", ondelete="SET NULL"), index=True,
    )
    reviewer_platform_role: Mapped[PlatformRole | None] = mapped_column(
        ENUM(PlatformRole, name="platform_role_enum", create_type=False)
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    reviewer_note: Mapped[str | None] = mapped_column("decision_notes", sa.String(1000))
    provisioned_organization_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("organizations.id", ondelete="SET NULL"), index=True,
    )
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now(), index=True)
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now(), onupdate=sa.func.now(),
    )


class OwnerActivationToken(Base):
    __tablename__ = "owner_activation_tokens"
    __table_args__ = (
        sa.Index("uq_owner_activation_one_active_per_app", "application_id", unique=True,
                 postgresql_where=sa.text("used_at IS NULL AND revoked_at IS NULL")),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    application_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("organization_applications.id", ondelete="CASCADE"), index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"), index=True)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("organizations.id", ondelete="CASCADE"), index=True,
    )
    # NULL means historical issuance: never infer password setup from inactivity.
    requires_password_setup: Mapped[bool | None]
    token_hash: Mapped[str] = mapped_column(sa.String(64), unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), index=True)
    used_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    email_status: Mapped[EmailStatus] = mapped_column(
        sa.Enum(EmailStatus, name="activation_email_status_enum"), server_default="PENDING",
    )
    email_sent_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    email_error: Mapped[str | None] = mapped_column(sa.String(500))
    resend_email_id: Mapped[str | None] = mapped_column(sa.String(120))
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())
