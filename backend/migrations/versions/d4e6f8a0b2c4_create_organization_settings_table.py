"""create organization_settings table

Revision ID: d4e6f8a0b2c4
Revises: c9f1a3b5d7e9
Create Date: 2026-12-24 23:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "d4e6f8a0b2c4"
down_revision: Union[str, Sequence[str], None] = "c9f1a3b5d7e9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create organization_settings table and backfill defaults for existing orgs."""
    op.create_table(
        "organization_settings",
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("display_name", sa.String(length=150), nullable=True),
        sa.Column("logo_url", sa.String(length=500), nullable=True),
        sa.Column("website", sa.String(length=500), nullable=True),
        sa.Column(
            "timezone",
            sa.String(length=64),
            server_default="UTC",
            nullable=False,
        ),
        sa.Column("country", sa.String(length=2), nullable=True),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("phone", sa.String(length=32), nullable=True),
        sa.Column(
            "default_language",
            sa.String(length=10),
            server_default="en",
            nullable=False,
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "allow_member_invites",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "allow_public_signup",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "session_timeout_minutes",
            sa.Integer(),
            server_default=sa.text("60"),
            nullable=False,
        ),
        sa.Column(
            "password_min_length",
            sa.Integer(),
            server_default=sa.text("8"),
            nullable=False,
        ),
        sa.Column(
            "require_special_character",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "require_number",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "require_uppercase",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "extra_settings",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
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
            "country IS NULL OR (char_length(country) = 2 AND country = upper(country))",
            name="ck_organization_settings_country_iso2",
        ),
        sa.CheckConstraint(
            "session_timeout_minutes >= 5 AND session_timeout_minutes <= 10080",
            name="ck_organization_settings_session_timeout_range",
        ),
        sa.CheckConstraint(
            "password_min_length >= 8 AND password_min_length <= 128",
            name="ck_organization_settings_password_min_length_range",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("organization_id"),
    )
    op.create_index(
        op.f("ix_organization_settings_country"),
        "organization_settings",
        ["country"],
        unique=False,
    )
    op.create_index(
        op.f("ix_organization_settings_is_active"),
        "organization_settings",
        ["is_active"],
        unique=False,
    )

    # Idempotently provision default settings for all existing organizations.
    op.execute(
        """
        INSERT INTO organization_settings (organization_id, display_name)
        SELECT id, name
        FROM organizations
        ON CONFLICT (organization_id) DO NOTHING
        """
    )


def downgrade() -> None:
    """Drop organization_settings table."""
    op.drop_index(
        op.f("ix_organization_settings_is_active"),
        table_name="organization_settings",
    )
    op.drop_index(
        op.f("ix_organization_settings_country"),
        table_name="organization_settings",
    )
    op.drop_table("organization_settings")
