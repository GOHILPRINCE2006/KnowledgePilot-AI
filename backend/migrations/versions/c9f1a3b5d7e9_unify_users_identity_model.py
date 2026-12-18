"""unify platform_users and organization_users into users table

Revision ID: c9f1a3b5d7e9
Revises: b7d2e4f9a1c3
Create Date: 2026-12-18 22:40:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "c9f1a3b5d7e9"
down_revision: Union[str, Sequence[str], None] = "b7d2e4f9a1c3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Safely unify platform_users and organization_users into users."""
    # Abort before any DDL changes if duplicate emails exist across both tables.
    op.execute(
        """
        DO $$
        DECLARE
            conflict_count INTEGER;
        BEGIN
            SELECT COUNT(*) INTO conflict_count
            FROM organization_users ou
            INNER JOIN platform_users pu ON lower(ou.email) = lower(pu.email);

            IF conflict_count > 0 THEN
                RAISE EXCEPTION
                    'Cannot automatically unify identity tables: % email(s) exist in both platform_users and organization_users. Resolve duplicates manually before retrying migration.',
                    conflict_count;
            END IF;
        END $$;
        """
    )

    # PostgreSQL requires a new enum value to be committed before it can be used.
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE platform_role_enum ADD VALUE IF NOT EXISTS 'NONE'")

    # 1. Rename platform_users -> users (preserves all rows, UUIDs, and incoming FKs).
    op.rename_table("platform_users", "users")
    op.execute(
        """
        ALTER TABLE users
        RENAME CONSTRAINT ck_platform_users_email_lowercase
        TO ck_users_email_lowercase
        """
    )
    op.execute("ALTER INDEX IF EXISTS ix_platform_users_email RENAME TO ix_users_email")
    op.execute(
        "ALTER INDEX IF EXISTS ix_platform_users_platform_role RENAME TO ix_users_platform_role"
    )
    op.execute("ALTER TABLE users ALTER COLUMN platform_role SET DEFAULT 'NONE'")

    # 2. Migrate organization_users into users with platform_role = 'NONE'.
    # Original UUIDs are preserved so organization_memberships.user_id stays valid.
    op.execute(
        """
        INSERT INTO users (
            id,
            full_name,
            email,
            password_hash,
            platform_role,
            is_active,
            is_verified,
            must_change_password,
            created_at,
            updated_at
        )
        SELECT
            id,
            full_name,
            lower(email),
            password_hash,
            'NONE'::platform_role_enum,
            is_active,
            is_verified,
            must_change_password,
            created_at,
            updated_at
        FROM organization_users
        """
    )

    # 3. Re-point organization_memberships.user_id FK from organization_users -> users.
    op.execute(
        """
        DO $$
        DECLARE
            fk_name TEXT;
        BEGIN
            SELECT conname INTO fk_name
            FROM pg_constraint
            WHERE conrelid = 'organization_memberships'::regclass
              AND contype = 'f'
              AND confrelid = 'organization_users'::regclass
            LIMIT 1;

            IF fk_name IS NOT NULL THEN
                EXECUTE format(
                    'ALTER TABLE organization_memberships DROP CONSTRAINT %I',
                    fk_name
                );
            END IF;
        END $$;
        """
    )
    op.create_foreign_key(
        "organization_memberships_user_id_fkey",
        "organization_memberships",
        "users",
        ["user_id"],
        ["id"],
        ondelete="CASCADE",
    )

    # 4. Align membership columns (invited_by, joined_at) and upgrade role enum.
    op.alter_column(
        "organization_memberships",
        "invited_by_id",
        new_column_name="invited_by",
    )
    op.create_index(
        op.f("ix_organization_memberships_invited_by"),
        "organization_memberships",
        ["invited_by"],
        unique=False,
    )
    op.alter_column(
        "organization_memberships",
        "created_at",
        new_column_name="joined_at",
    )

    op.execute(
        "CREATE TYPE organization_role_enum_new AS ENUM ('OWNER', 'ADMIN', 'MEMBER')"
    )
    op.execute(
        "ALTER TABLE organization_memberships ALTER COLUMN role DROP DEFAULT"
    )
    op.execute(
        """
        ALTER TABLE organization_memberships
        ALTER COLUMN role TYPE organization_role_enum_new
        USING (
            CASE
                WHEN role::text = 'ORG_ADMIN' THEN 'OWNER'
                ELSE role::text
            END
        )::organization_role_enum_new
        """
    )
    op.execute("DROP TYPE organization_role_enum")
    op.execute(
        "ALTER TYPE organization_role_enum_new RENAME TO organization_role_enum"
    )
    op.execute(
        "ALTER TABLE organization_memberships ALTER COLUMN role SET DEFAULT 'MEMBER'"
    )

    # 5. Drop organization_users only after verifying every row is preserved in users.
    op.execute(
        """
        DO $$
        DECLARE
            missing_count INTEGER;
        BEGIN
            SELECT COUNT(*) INTO missing_count
            FROM organization_users ou
            LEFT JOIN users u ON u.id = ou.id
            WHERE u.id IS NULL;

            IF missing_count > 0 THEN
                RAISE EXCEPTION
                    'Refusing to drop organization_users: % record(s) were not migrated to users.',
                    missing_count;
            END IF;
        END $$;
        """
    )
    op.drop_index(
        op.f("ix_organization_users_email"),
        table_name="organization_users",
    )
    op.drop_table("organization_users")


def downgrade() -> None:
    """Safely restore platform_users and organization_users from unified users table."""
    # Refuse downgrade if platform admins hold org memberships that cannot be represented
    # in the legacy dual-table schema without data loss.
    op.execute(
        """
        DO $$
        DECLARE
            platform_member_count INTEGER;
        BEGIN
            SELECT COUNT(*) INTO platform_member_count
            FROM organization_memberships om
            INNER JOIN users u ON u.id = om.user_id
            WHERE u.platform_role <> 'NONE'::platform_role_enum;

            IF platform_member_count > 0 THEN
                RAISE EXCEPTION
                    'Cannot downgrade automatically: % organization membership(s) belong to users with platform_role != NONE.',
                    platform_member_count;
            END IF;
        END $$;
        """
    )

    # 1. Recreate organization_users table.
    op.create_table(
        "organization_users",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("full_name", sa.String(length=150), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "is_verified",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "must_change_password",
            sa.Boolean(),
            server_default=sa.text("true"),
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
            "email = lower(email)",
            name="ck_organization_users_email_lowercase",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_organization_users_email"),
        "organization_users",
        ["email"],
        unique=True,
    )

    # 2. Copy non-platform users back into organization_users (preserving UUIDs).
    op.execute(
        """
        INSERT INTO organization_users (
            id,
            full_name,
            email,
            password_hash,
            is_active,
            is_verified,
            must_change_password,
            created_at,
            updated_at
        )
        SELECT
            id,
            full_name,
            email,
            password_hash,
            is_active,
            is_verified,
            must_change_password,
            created_at,
            updated_at
        FROM users
        WHERE platform_role = 'NONE'::platform_role_enum
        """
    )

    # 3. Restore organization_memberships FK, column names, and legacy role enum.
    op.drop_constraint(
        "organization_memberships_user_id_fkey",
        "organization_memberships",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "organization_memberships_user_id_fkey",
        "organization_memberships",
        "organization_users",
        ["user_id"],
        ["id"],
        ondelete="CASCADE",
    )

    op.drop_index(
        op.f("ix_organization_memberships_invited_by"),
        table_name="organization_memberships",
    )
    op.alter_column(
        "organization_memberships",
        "invited_by",
        new_column_name="invited_by_id",
    )
    op.alter_column(
        "organization_memberships",
        "joined_at",
        new_column_name="created_at",
    )

    op.execute(
        "CREATE TYPE organization_role_enum_old AS ENUM ('ORG_ADMIN', 'MEMBER')"
    )
    op.execute(
        "ALTER TABLE organization_memberships ALTER COLUMN role DROP DEFAULT"
    )
    op.execute(
        """
        ALTER TABLE organization_memberships
        ALTER COLUMN role TYPE organization_role_enum_old
        USING (
            CASE
                WHEN role::text IN ('OWNER', 'ADMIN') THEN 'ORG_ADMIN'
                ELSE role::text
            END
        )::organization_role_enum_old
        """
    )
    op.execute("DROP TYPE organization_role_enum")
    op.execute(
        "ALTER TYPE organization_role_enum_old RENAME TO organization_role_enum"
    )
    op.execute(
        "ALTER TABLE organization_memberships ALTER COLUMN role SET DEFAULT 'MEMBER'"
    )

    # 4. Remove migrated NONE users from users and rename users -> platform_users.
    op.execute("DELETE FROM users WHERE platform_role = 'NONE'::platform_role_enum")
    op.execute("ALTER TABLE users ALTER COLUMN platform_role DROP DEFAULT")
    op.execute(
        "CREATE TYPE platform_role_enum_old AS ENUM ('SUPER_ADMIN', 'ADMIN')"
    )
    op.execute(
        """
        ALTER TABLE users
        ALTER COLUMN platform_role TYPE platform_role_enum_old
        USING platform_role::text::platform_role_enum_old
        """
    )
    op.execute("DROP TYPE platform_role_enum")
    op.execute("ALTER TYPE platform_role_enum_old RENAME TO platform_role_enum")
    op.execute(
        """
        ALTER TABLE users
        RENAME CONSTRAINT ck_users_email_lowercase
        TO ck_platform_users_email_lowercase
        """
    )
    op.execute("ALTER INDEX IF EXISTS ix_users_email RENAME TO ix_platform_users_email")
    op.execute(
        "ALTER INDEX IF EXISTS ix_users_platform_role RENAME TO ix_platform_users_platform_role"
    )
    op.rename_table("users", "platform_users")
