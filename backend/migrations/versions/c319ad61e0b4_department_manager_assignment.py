"""Link each organization Manager to at most one department in that organization."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "c319ad61e0b4"
down_revision = "b842d50c1f73"
branch_labels = None
depends_on = None

MEMBERS = "organization_memberships"


def upgrade() -> None:
    op.create_unique_constraint("uq_departments_org_id", "departments", ["organization_id", "id"])
    op.add_column(MEMBERS, sa.Column("managed_department_id", UUID(as_uuid=True), nullable=True))
    op.create_index("ix_organization_memberships_managed_department_id", MEMBERS, ["managed_department_id"])
    op.create_foreign_key(
        "fk_membership_managed_department", MEMBERS, "departments",
        ["organization_id", "managed_department_id"], ["organization_id", "id"],
    )
    op.create_check_constraint(
        "ck_managed_department_active_manager", MEMBERS,
        "managed_department_id IS NULL OR (role = 'ADMIN' AND is_active)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_managed_department_active_manager", MEMBERS, type_="check")
    op.drop_constraint("fk_membership_managed_department", MEMBERS, type_="foreignkey")
    op.drop_index("ix_organization_memberships_managed_department_id", table_name=MEMBERS)
    op.drop_column(MEMBERS, "managed_department_id")
    op.drop_constraint("uq_departments_org_id", "departments", type_="unique")
