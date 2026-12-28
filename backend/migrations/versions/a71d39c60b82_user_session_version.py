"""Revoke platform and organization JWTs together on password change."""

import sqlalchemy as sa
from alembic import op

revision = "a71d39c60b82"
down_revision = "54c0b92a7d31"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users", sa.Column("session_version", sa.Integer(), nullable=False, server_default="0")
    )


def downgrade() -> None:
    op.drop_column("users", "session_version")
