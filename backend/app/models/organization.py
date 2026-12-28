import re
import uuid
from datetime import datetime, timezone
from enum import StrEnum
from typing import TYPE_CHECKING

import sqlalchemy as sa
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, query_expression, relationship, validates

from app.db.base import Base
from app.models.user import User, normalize_email

if TYPE_CHECKING:
    from app.models.department import Department
    from app.models.organization_settings import OrganizationSettings

_SLUG_CLEAN_RE = re.compile(r"[^a-z0-9]+")


class OrganizationStatus(StrEnum):
    """Lifecycle status for tenant organizations."""

    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"


class OrganizationRole(StrEnum):
    """Organization roles. API and PostgreSQL use ADMIN for Manager and MEMBER for Employee."""

    OWNER = "OWNER"
    MANAGER = "ADMIN"
    EMPLOYEE = "MEMBER"

    @property
    def can_manage(self) -> bool:
        return self in (OrganizationRole.OWNER, OrganizationRole.MANAGER)


def normalize_slug(value: str) -> str:
    """Normalize an organization slug to lowercase kebab-case."""
    return _SLUG_CLEAN_RE.sub("-", value.strip().lower()).strip("-")


def normalize_domain(value: str) -> str:
    """Normalize an organization domain name to lowercase without trailing dot."""
    return value.strip().lower().rstrip(".")


class Organization(Base):
    """Tenant organization managed from the KnowledgePilot AI platform layer."""

    __tablename__ = "organizations"
    __table_args__ = (
        CheckConstraint(
            "slug = lower(slug)",
            name="ck_organizations_slug_lowercase",
        ),
        CheckConstraint(
            "contact_email IS NULL OR contact_email = lower(contact_email)",
            name="ck_organizations_contact_email_lowercase",
        ),
        CheckConstraint(
            "domain IS NULL OR domain = lower(domain)",
            name="ck_organizations_domain_lowercase",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    slug: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        unique=True,
        index=True,
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    contact_email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    domain: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[OrganizationStatus] = mapped_column(
        Enum(
            OrganizationStatus,
            name="organization_status_enum",
            native_enum=True,
            create_constraint=True,
        ),
        nullable=False,
        default=OrganizationStatus.ACTIVE,
        server_default=OrganizationStatus.ACTIVE.value,
        index=True,
    )
    status_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        server_default=sa.func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        server_default=sa.func.now(),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    departments: Mapped[list["Department"]] = relationship(
        back_populates="organization", cascade="all, delete-orphan", passive_deletes=True
    )
    memberships: Mapped[list["OrganizationMembership"]] = relationship(
        back_populates="organization",
        cascade="all, delete-orphan",
    )
    settings: Mapped["OrganizationSettings | None"] = relationship(
        back_populates="organization",
        uselist=False,
        cascade="all, delete-orphan",
    )

    @validates("name")
    def _validate_name(self, _key: str, value: str) -> str:
        return value.strip()

    @validates("slug")
    def _validate_slug(self, _key: str, value: str) -> str:
        return normalize_slug(value)

    @validates("description")
    def _validate_description(self, _key: str, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @validates("contact_email")
    def _validate_contact_email(self, _key: str, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = normalize_email(value)
        return normalized or None

    @validates("domain")
    def _validate_domain(self, _key: str, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = normalize_domain(value)
        return normalized or None

    @validates("status_reason")
    def _validate_status_reason(self, _key: str, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class OrganizationMembership(Base):
    """Links a unified user to a tenant organization with an independent org role."""

    __tablename__ = "organization_memberships"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "user_id",
            name="uq_organization_memberships_org_user",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "managed_department_id"],
            ["departments.organization_id", "departments.id"],
            name="fk_membership_managed_department",
        ),
        CheckConstraint(
            "managed_department_id IS NULL OR (role = 'ADMIN' AND is_active)",
            name="ck_managed_department_active_manager",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    managed_department_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    managed_department: Mapped["Department | None"] = relationship(viewonly=True)
    has_department_memberships: Mapped[bool | None] = query_expression()
    role: Mapped[OrganizationRole] = mapped_column(
        Enum(
            OrganizationRole,
            name="organization_role_enum",
            values_callable=lambda roles: [role.value for role in roles],
            native_enum=True,
            create_constraint=True,
        ),
        nullable=False,
        default=OrganizationRole.EMPLOYEE,
        server_default=OrganizationRole.EMPLOYEE.value,
        index=True,
    )
    invited_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        server_default=sa.func.now(),
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=sa.true(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        server_default=sa.func.now(),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    organization: Mapped[Organization] = relationship(back_populates="memberships")
    user: Mapped[User] = relationship(
        back_populates="memberships",
        foreign_keys=[user_id],
    )
