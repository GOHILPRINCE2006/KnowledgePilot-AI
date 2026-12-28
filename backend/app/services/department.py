import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.department import Department


class DuplicateDepartmentName(Exception):
    """The organization already has a department with this name."""


def get_department(
    db: Session, organization_id: uuid.UUID, department_id: uuid.UUID
) -> Department | None:
    return db.scalar(
        select(Department).where(
            Department.organization_id == organization_id,
            Department.id == department_id,
        )
    )


def list_departments(
    db: Session, *, organization_id: uuid.UUID, is_active: bool | None, limit: int, offset: int
) -> tuple[list[Department], int]:
    filters = [Department.organization_id == organization_id]
    if is_active is not None:
        filters.append(Department.is_active.is_(is_active))
    total = db.scalar(select(func.count(Department.id)).where(*filters))
    items = db.scalars(
        select(Department)
        .where(*filters)
        .order_by(func.lower(Department.name), Department.id)
        .limit(limit)
        .offset(offset)
    )
    return list(items), total or 0


def save_department(db: Session, department: Department) -> Department:
    """Rely on the unique index so concurrent creates and renames are safe."""
    db.add(department)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if getattr(getattr(exc.orig, "diag", None), "constraint_name", None) == "uq_departments_org_name":
            raise DuplicateDepartmentName from exc
        raise
    db.refresh(department)
    return department
