import uuid
from datetime import datetime, timezone
from enum import StrEnum
from typing import TYPE_CHECKING

import sqlalchemy as sa
from sqlalchemy import CheckConstraint, DateTime, Enum, ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import ENUM, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from app.db.base import Base
from app.models.organization import OrganizationRole
from app.models.user import normalize_email

if TYPE_CHECKING:
    from app.models.department import Department
    from app.models.organization import Organization
    from app.models.user import User


class InvitationStatus(StrEnum):
    """Lifecycle status of an organization email invitation."""

    PENDING = "PENDING"
    ACCEPTED = "ACCEPTED"
    EXPIRED = "EXPIRED"
    REVOKED = "REVOKED"


class OrganizationInvitation(Base):
    """Email invitation granting a user membership in an organization upon acceptance."""

    __tablename__ = "organization_invitations"
    __table_args__ = (
        CheckConstraint(
            "email = lower(email)",
            name="ck_organization_invitations_email_lowercase",
        ),
        CheckConstraint(
            "char_length(invitation_token_hash) = 64",
            name="ck_organization_invitations_token_hash_len",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "department_id"], ["departments.organization_id", "departments.id"],
            name="fk_invitation_department",
        ),
        CheckConstraint("department_id IS NULL OR role = 'MEMBER'", name="ck_department_invite_employee"),
        Index(
            "uq_organization_invitations_pending_org_email",
            "organization_id",
            "email",
            unique=True,
            postgresql_where=sa.text("status = 'PENDING' AND department_id IS NULL"),
        ),
        Index(
            "uq_pending_department_email", "department_id", "email", unique=True,
            postgresql_where=sa.text("status = 'PENDING' AND department_id IS NOT NULL"),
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
    department_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    department: Mapped["Department | None"] = relationship(viewonly=True)
    email: Mapped[str] = mapped_column(
        String(320),
        nullable=False,
        index=True,
    )
    role: Mapped[OrganizationRole] = mapped_column(
        ENUM(
            OrganizationRole,
            name="organization_role_enum",
            values_callable=lambda roles: [role.value for role in roles],
            create_type=False,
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
    invitation_token_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        unique=True,
        index=True,
    )
    status: Mapped[InvitationStatus] = mapped_column(
        Enum(
            InvitationStatus,
            name="invitation_status_enum",
            native_enum=True,
            create_constraint=True,
        ),
        nullable=False,
        default=InvitationStatus.PENDING,
        server_default=InvitationStatus.PENDING.value,
        index=True,
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        index=True,
    )
    accepted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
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

    organization: Mapped["Organization"] = relationship()
    inviter: Mapped["User | None"] = relationship(foreign_keys=[invited_by])

    @property
    def department_name(self) -> str | None:
        return self.department.name if self.department else None

    @validates("email")
    def _validate_email(self, _key: str, value: str) -> str:
        return normalize_email(value)
