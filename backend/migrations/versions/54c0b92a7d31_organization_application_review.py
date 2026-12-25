"""Adopt the bridged application and owner activation tables; preserve all rows."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ENUM

revision = "54c0b92a7d31"
down_revision = "f1a2b3c4d5e6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The historical bridge intentionally didn't create these on fresh installs.
    bind = op.get_bind()
    schema = sa.inspect(bind)
    if not schema.has_table("organization_applications"):
        ENUM("PENDING", "APPROVED", "REJECTED", name="organization_application_status_enum").create(
            bind, checkfirst=True
        )
        op.execute("""
            CREATE TABLE organization_applications (
                id uuid PRIMARY KEY,
                organization_name varchar(150) NOT NULL,
                company_email varchar(320) NOT NULL,
                industry varchar(100), company_size varchar(50), country varchar(100),
                business_address varchar(500), website varchar(255), organization_description text,
                owner_full_name varchar(150) NOT NULL, owner_email varchar(320) NOT NULL,
                owner_contact_number varchar(32), owner_job_title varchar(120),
                status organization_application_status_enum NOT NULL DEFAULT 'PENDING',
                reviewed_by_id uuid REFERENCES users(id) ON DELETE SET NULL,
                reviewed_at timestamptz, decision_notes varchar(1000),
                provisioned_organization_id uuid REFERENCES organizations(id) ON DELETE SET NULL,
                created_at timestamptz NOT NULL DEFAULT now(),
                updated_at timestamptz NOT NULL DEFAULT now(),
                CONSTRAINT ck_org_apps_company_email_lowercase CHECK (company_email = lower(company_email)),
                CONSTRAINT ck_org_apps_owner_email_lowercase CHECK (owner_email = lower(owner_email))
            )
        """)
        op.execute("ALTER TABLE organization_applications ENABLE ROW LEVEL SECURITY")
        for field in ("company_email", "owner_email", "status", "reviewed_by_id",
                      "provisioned_organization_id", "created_at"):
            op.create_index(f"ix_organization_applications_{field}", "organization_applications", [field])
        for field in ("company_email", "owner_email"):
            op.create_index(f"uq_org_apps_pending_{field}", "organization_applications", [field],
                            unique=True, postgresql_where=sa.text("status = 'PENDING'"))
    else:
        for field in ("industry", "company_size", "country", "business_address", "owner_contact_number"):
            op.alter_column("organization_applications", field, nullable=True)

    op.add_column("organization_applications", sa.Column(
        "reviewer_platform_role",
        ENUM("SUPER_ADMIN", "ADMIN", "NONE", name="platform_role_enum", create_type=False),
        nullable=True,
    ))

    if not schema.has_table("owner_activation_tokens"):
        ENUM("PENDING", "SENT", "FAILED", name="activation_email_status_enum").create(
            bind, checkfirst=True
        )
        op.execute("""
            CREATE TABLE owner_activation_tokens (
                id uuid PRIMARY KEY,
                application_id uuid NOT NULL REFERENCES organization_applications(id) ON DELETE CASCADE,
                user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
                token_hash varchar(64) NOT NULL, expires_at timestamptz NOT NULL,
                used_at timestamptz, revoked_at timestamptz,
                email_status activation_email_status_enum NOT NULL DEFAULT 'PENDING',
                email_sent_at timestamptz, email_error varchar(500), resend_email_id varchar(120),
                created_at timestamptz NOT NULL DEFAULT now()
            )
        """)
        op.execute("ALTER TABLE owner_activation_tokens ENABLE ROW LEVEL SECURITY")
        for field in ("application_id", "user_id", "organization_id", "token_hash", "expires_at"):
            op.create_index(f"ix_owner_activation_tokens_{field}", "owner_activation_tokens", [field],
                            unique=field == "token_hash")
        op.create_index("uq_owner_activation_one_active_per_app", "owner_activation_tokens",
                        ["application_id"], unique=True,
                        postgresql_where=sa.text("used_at IS NULL AND revoked_at IS NULL"))

    # Historical rows lack evidence that the account was created for this token.
    op.add_column("owner_activation_tokens", sa.Column("requires_password_setup", sa.Boolean(), nullable=True))


def downgrade() -> None:
    raise NotImplementedError("Forward-only migration: preserve legacy tables and review history.")
