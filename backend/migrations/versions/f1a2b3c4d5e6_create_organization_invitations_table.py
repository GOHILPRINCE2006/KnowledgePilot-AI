"""create organization_invitations table

Revision ID: f1a2b3c4d5e6
Revises: e5f7a9b1c3d5
Create Date: 2026-12-24 23:55:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "f1a2b3c4d5e6"
down_revision: Union[str, Sequence[str], None] = "e5f7a9b1c3d5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create organization_invitations table without modifying existing tables."""
    op.create_table(
        "organization_invitations",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column(
            "role",
            postgresql.ENUM(
                "OWNER",
                "ADMIN",
                "MEMBER",
                name="organization_role_enum",
                create_type=False,
            ),
            server_default=sa.text("'MEMBER'::organization_role_enum"),
            nullable=False,
        ),
        sa.Column("invited_by", sa.UUID(), nullable=True),
        sa.Column("invitation_token_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "PENDING",
                "ACCEPTED",
                "EXPIRED",
                "REVOKED",
                name="invitation_status_enum",
                create_constraint=True,
            ),
            server_default=sa.text("'PENDING'"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "email = lower(email)",
            name="ck_organization_invitations_email_lowercase",
        ),
        sa.CheckConstraint(
            "char_length(invitation_token_hash) = 64",
            name="ck_organization_invitations_token_hash_len",
        ),
        sa.ForeignKeyConstraint(
            ["invited_by"],
            ["users.id"],
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_organization_invitations_organization_id"),
        "organization_invitations",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_organization_invitations_email"),
        "organization_invitations",
        ["email"],
        unique=False,
    )
    op.create_index(
        op.f("ix_organization_invitations_role"),
        "organization_invitations",
        ["role"],
        unique=False,
    )
    op.create_index(
        op.f("ix_organization_invitations_invited_by"),
        "organization_invitations",
        ["invited_by"],
        unique=False,
    )
    op.create_index(
        op.f("ix_organization_invitations_invitation_token_hash"),
        "organization_invitations",
        ["invitation_token_hash"],
        unique=True,
    )
    op.create_index(
        op.f("ix_organization_invitations_status"),
        "organization_invitations",
        ["status"],
        unique=False,
    )
    op.create_index(
        op.f("ix_organization_invitations_expires_at"),
        "organization_invitations",
        ["expires_at"],
        unique=False,
    )
    op.create_index(
        "uq_organization_invitations_pending_org_email",
        "organization_invitations",
        ["organization_id", "email"],
        unique=True,
        postgresql_where=sa.text("status = 'PENDING'"),
    )


def downgrade() -> None:
    """Drop organization_invitations table and invitation_status_enum only."""
    op.drop_index(
        "uq_organization_invitations_pending_org_email",
        table_name="organization_invitations",
    )
    op.drop_index(
        op.f("ix_organization_invitations_expires_at"),
        table_name="organization_invitations",
    )
    op.drop_index(
        op.f("ix_organization_invitations_status"),
        table_name="organization_invitations",
    )
    op.drop_index(
        op.f("ix_organization_invitations_invitation_token_hash"),
        table_name="organization_invitations",
    )
    op.drop_index(
        op.f("ix_organization_invitations_invited_by"),
        table_name="organization_invitations",
    )
    op.drop_index(
        op.f("ix_organization_invitations_role"),
        table_name="organization_invitations",
    )
    op.drop_index(
        op.f("ix_organization_invitations_email"),
        table_name="organization_invitations",
    )
    op.drop_index(
        op.f("ix_organization_invitations_organization_id"),
        table_name="organization_invitations",
    )
    op.drop_table("organization_invitations")
    sa.Enum(
        "PENDING",
        "ACCEPTED",
        "EXPIRED",
        "REVOKED",
        name="invitation_status_enum",
    ).drop(op.get_bind(), checkfirst=True)
