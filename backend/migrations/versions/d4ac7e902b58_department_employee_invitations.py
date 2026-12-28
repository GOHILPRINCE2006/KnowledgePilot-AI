"""Department-scoped invitations and independent employee memberships."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "d4ac7e902b58"
down_revision = "c319ad61e0b4"
branch_labels = None
depends_on = None

INVITES = "organization_invitations"
PENDING = "uq_organization_invitations_pending_org_email"


def upgrade() -> None:
    op.create_table(
        "department_memberships",
        sa.Column("department_id", UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", UUID(as_uuid=True), nullable=False),
        sa.Column("joined_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(
            ["organization_id", "department_id"], ["departments.organization_id", "departments.id"],
            ondelete="CASCADE", name="fk_department_membership_department",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "user_id"],
            ["organization_memberships.organization_id", "organization_memberships.user_id"],
            ondelete="CASCADE", name="fk_department_membership_member",
        ),
    )
    op.create_index("ix_department_membership_member", "department_memberships", ["organization_id", "user_id"])
    op.add_column(INVITES, sa.Column("department_id", UUID(as_uuid=True), nullable=True))
    op.create_index("ix_organization_invitations_department_id", INVITES, ["department_id"])
    op.create_foreign_key("fk_invitation_department", INVITES, "departments",
                          ["organization_id", "department_id"], ["organization_id", "id"])
    op.create_check_constraint("ck_department_invite_employee", INVITES,
                               "department_id IS NULL OR role = 'MEMBER'")
    op.drop_index(PENDING, table_name=INVITES)
    op.create_index(PENDING, INVITES, ["organization_id", "email"], unique=True,
                    postgresql_where=sa.text("status = 'PENDING' AND department_id IS NULL"))
    op.create_index("uq_pending_department_email", INVITES, ["department_id", "email"], unique=True,
                    postgresql_where=sa.text("status = 'PENDING' AND department_id IS NOT NULL"))


def downgrade() -> None:
    if op.get_bind().scalar(sa.text(
        "SELECT EXISTS (SELECT FROM department_memberships) OR "
        "EXISTS (SELECT FROM organization_invitations WHERE department_id IS NOT NULL)"
    )):
        raise RuntimeError("Cannot downgrade without losing department membership or invitation data.")
    op.drop_index("uq_pending_department_email", table_name=INVITES)
    op.drop_index(PENDING, table_name=INVITES)
    op.create_index(PENDING, INVITES, ["organization_id", "email"], unique=True,
                    postgresql_where=sa.text("status = 'PENDING'"))
    op.drop_column(INVITES, "department_id")
    op.drop_table("department_memberships")
