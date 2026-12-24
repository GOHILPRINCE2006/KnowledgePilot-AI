"""merge d4e6f8a0b2c4 and a2b3c4d5e6f7 and reconcile organization_role_enum

Revision ID: e5f7a9b1c3d5
Revises: d4e6f8a0b2c4, a2b3c4d5e6f7
Create Date: 2026-12-24 23:28:30.000000

Reconciliation actions
----------------------
- Safely converts ``organization_role_enum`` from the legacy live values
  ``('OWNER', 'MANAGER', 'EMPLOYEE')`` to ``('OWNER', 'ADMIN', 'MEMBER')``
  using explicit mapping:
    - OWNER    -> OWNER
    - MANAGER  -> ADMIN
    - EMPLOYEE -> MEMBER
  and sets the column default to ``'MEMBER'::organization_role_enum``.
- If ``organization_role_enum`` already contains ``('OWNER', 'ADMIN', 'MEMBER')``
  (for example on a fresh database), this step is a clean no-op.
- Preserves all existing rows and additive live objects untouched:
  ``audit_logs``, ``organization_applications``, ``owner_activation_tokens``,
  ``users.token_version``, and ``organization_memberships.token_version``.
"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = "e5f7a9b1c3d5"
down_revision: Union[str, Sequence[str], None] = (
    "d4e6f8a0b2c4",
    "a2b3c4d5e6f7",
)
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Reconcile organization_role_enum to ('OWNER', 'ADMIN', 'MEMBER') safely."""
    op.execute(
        """
        DO $$
        DECLARE
            current_labels TEXT[];
        BEGIN
            SELECT array_agg(e.enumlabel ORDER BY e.enumsortorder)
            INTO current_labels
            FROM pg_type t
            JOIN pg_enum e ON t.oid = e.enumtypid
            JOIN pg_namespace n ON n.oid = t.typnamespace
            WHERE n.nspname = current_schema()
              AND t.typname = 'organization_role_enum';

            IF current_labels = ARRAY['OWNER', 'ADMIN', 'MEMBER']::TEXT[] THEN
                -- Already matches repository models (fresh DB or previously reconciled).
                RETURN;
            END IF;

            IF current_labels = ARRAY['OWNER', 'MANAGER', 'EMPLOYEE']::TEXT[] THEN
                CREATE TYPE organization_role_enum_new AS ENUM ('OWNER', 'ADMIN', 'MEMBER');

                ALTER TABLE organization_memberships
                    ALTER COLUMN role DROP DEFAULT;

                ALTER TABLE organization_memberships
                    ALTER COLUMN role TYPE organization_role_enum_new
                    USING (
                        CASE role::text
                            WHEN 'OWNER' THEN 'OWNER'
                            WHEN 'MANAGER' THEN 'ADMIN'
                            WHEN 'EMPLOYEE' THEN 'MEMBER'
                            ELSE role::text
                        END
                    )::organization_role_enum_new;

                DROP TYPE organization_role_enum;

                ALTER TYPE organization_role_enum_new
                    RENAME TO organization_role_enum;

                ALTER TABLE organization_memberships
                    ALTER COLUMN role SET DEFAULT 'MEMBER'::organization_role_enum;

                RETURN;
            END IF;

            RAISE EXCEPTION
                'Unexpected organization_role_enum labels during reconciliation: %',
                current_labels;
        END $$;
        """
    )


def downgrade() -> None:
    """Restore legacy ('OWNER', 'MANAGER', 'EMPLOYEE') enum on bridged live DBs."""
    op.execute(
        """
        DO $$
        DECLARE
            current_labels TEXT[];
            is_bridged_live_db BOOLEAN;
        BEGIN
            SELECT EXISTS (
                SELECT 1
                FROM information_schema.tables
                WHERE table_schema = current_schema()
                  AND table_name = 'audit_logs'
            ) INTO is_bridged_live_db;

            IF NOT is_bridged_live_db THEN
                RETURN;
            END IF;

            SELECT array_agg(e.enumlabel ORDER BY e.enumsortorder)
            INTO current_labels
            FROM pg_type t
            JOIN pg_enum e ON t.oid = e.enumtypid
            JOIN pg_namespace n ON n.oid = t.typnamespace
            WHERE n.nspname = current_schema()
              AND t.typname = 'organization_role_enum';

            IF current_labels = ARRAY['OWNER', 'MANAGER', 'EMPLOYEE']::TEXT[] THEN
                RETURN;
            END IF;

            IF current_labels = ARRAY['OWNER', 'ADMIN', 'MEMBER']::TEXT[] THEN
                CREATE TYPE organization_role_enum_old AS ENUM ('OWNER', 'MANAGER', 'EMPLOYEE');

                ALTER TABLE organization_memberships
                    ALTER COLUMN role DROP DEFAULT;

                ALTER TABLE organization_memberships
                    ALTER COLUMN role TYPE organization_role_enum_old
                    USING (
                        CASE role::text
                            WHEN 'OWNER' THEN 'OWNER'
                            WHEN 'ADMIN' THEN 'MANAGER'
                            WHEN 'MEMBER' THEN 'EMPLOYEE'
                            ELSE role::text
                        END
                    )::organization_role_enum_old;

                DROP TYPE organization_role_enum;

                ALTER TYPE organization_role_enum_old
                    RENAME TO organization_role_enum;

                ALTER TABLE organization_memberships
                    ALTER COLUMN role SET DEFAULT 'EMPLOYEE'::organization_role_enum;

                RETURN;
            END IF;

            RAISE EXCEPTION
                'Unexpected organization_role_enum labels during downgrade: %',
                current_labels;
        END $$;
        """
    )
