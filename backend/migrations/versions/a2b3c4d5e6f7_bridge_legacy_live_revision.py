"""bridge orphaned live database revision a2b3c4d5e6f7

Revision ID: a2b3c4d5e6f7
Revises: c9f1a3b5d7e9
Create Date: 2026-12-24 23:28:00.000000

Historical context
------------------
The live Supabase database was already migrated to revision ``a2b3c4d5e6f7``
outside of this repository's Git history. At that revision, the database
already contained all schema changes from:
  - a4b696c114c8 (platform_users)
  - b7d2e4f9a1c3 (organizations & memberships)
  - c9f1a3b5d7e9 (unified users table)

In addition, the live database introduced additive objects that are NOT
part of the current SQLAlchemy models:
  - audit_logs table
  - organization_applications table
  - owner_activation_tokens table
  - users.token_version (integer NOT NULL DEFAULT 1)
  - organization_memberships.token_version (integer NOT NULL DEFAULT 1)
  - organization_role_enum values ('OWNER', 'MANAGER', 'EMPLOYEE')

This bridging revision restores Alembic ancestry for ``a2b3c4d5e6f7``
without rewriting history or running ``alembic stamp``. It is intentionally
non-destructive and performs no DDL so that:
  - On the live DB (already at a2b3c4d5e6f7), Alembic moves forward cleanly
    through d4e6f8a0b2c4 and merge revision e5f7a9b1c3d5.
  - On a fresh DB, this branch merges cleanly with d4e6f8a0b2c4 at
    e5f7a9b1c3d5 without introducing unmodeled tables.
"""
from typing import Sequence, Union


# revision identifiers, used by Alembic.
revision: str = "a2b3c4d5e6f7"
down_revision: Union[str, Sequence[str], None] = "c9f1a3b5d7e9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """No-op bridge anchoring existing live database revision a2b3c4d5e6f7."""


def downgrade() -> None:
    """No-op downgrade; preserves all additive live tables and columns."""
