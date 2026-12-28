import uuid

from sqlalchemy import and_, delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.department import Department, DepartmentMembership
from app.models.organization import OrganizationMembership, OrganizationRole
from app.models.user import User


class DuplicateDepartmentName(Exception):
    """The organization already has a department with this name."""


def _employees(department: Department):
    # Department links can outlive role changes. Use the current organization role.
    return (
        select(
            DepartmentMembership.user_id, User.full_name, User.email,
            OrganizationMembership.role, DepartmentMembership.joined_at,
        )
        .select_from(DepartmentMembership)
        .join(OrganizationMembership, and_(
            OrganizationMembership.organization_id == DepartmentMembership.organization_id,
            OrganizationMembership.user_id == DepartmentMembership.user_id,
        ))
        .join(OrganizationMembership.user)
        .where(
            DepartmentMembership.organization_id == department.organization_id,
            DepartmentMembership.department_id == department.id,
            OrganizationMembership.role == OrganizationRole.EMPLOYEE,
        )
    )


def list_department_members(db: Session, department: Department, *, limit: int, offset: int):
    query = _employees(department)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    items = db.execute(
        query.order_by(func.lower(User.full_name), User.id).limit(limit).offset(offset)
    ).all()
    return items, total or 0


def get_employee_membership(db: Session, department: Department, user_id: uuid.UUID):
    if not department.is_active:
        return None
    return db.execute(_employees(department).where(DepartmentMembership.user_id == user_id)).one_or_none()


def remove_department_employee(db: Session, department: Department, user_id: uuid.UUID) -> bool:
    # Lock the role and the link together so a concurrent promotion cannot be removed.
    target = db.execute(
        _employees(department)
        .where(DepartmentMembership.user_id == user_id)
        .with_for_update(of=[OrganizationMembership, DepartmentMembership])
    ).one_or_none()
    if target is None:
        return False
    db.execute(delete(DepartmentMembership).where(
        DepartmentMembership.organization_id == department.organization_id,
        DepartmentMembership.department_id == department.id,
        DepartmentMembership.user_id == user_id,
    ))
    db.commit()
    return True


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


class ManagerAssignmentConflict(Exception):
    """A manager or department is no longer eligible for assignment."""


def list_managers(db: Session, department: Department, *, available: bool = False):
    filters = [
        OrganizationMembership.organization_id == department.organization_id,
        OrganizationMembership.role == OrganizationRole.MANAGER,
        OrganizationMembership.is_active.is_(True),
    ]
    if available:
        if not department.is_active:
            return []
        filters.extend([OrganizationMembership.managed_department_id.is_(None), User.is_active.is_(True)])
    else:
        filters.append(OrganizationMembership.managed_department_id == department.id)
    return db.execute(
        select(OrganizationMembership.id.label("membership_id"), User.full_name, User.email)
        .join(OrganizationMembership.user)
        .where(*filters)
        .order_by(func.lower(User.full_name), OrganizationMembership.id)
    ).all()


def assign_managers(db: Session, department: Department, membership_ids: list[uuid.UUID]) -> None:
    # Serialize with deactivation, then lock candidates in a consistent order.
    active = db.scalar(
        select(Department.is_active).where(
            Department.organization_id == department.organization_id, Department.id == department.id
        ).with_for_update()
    )
    if not active:
        raise ManagerAssignmentConflict("Inactive departments cannot receive Managers.")
    managers = db.scalars(
        select(OrganizationMembership)
        .join(OrganizationMembership.user)
        .where(
            OrganizationMembership.organization_id == department.organization_id,
            OrganizationMembership.id.in_(membership_ids),
            OrganizationMembership.role == OrganizationRole.MANAGER,
            OrganizationMembership.is_active.is_(True),
            User.is_active.is_(True),
        )
        .order_by(OrganizationMembership.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    if len(managers) != len(membership_ids):
        raise ManagerAssignmentConflict("Choose distinct, active Managers from this organization.")
    if any(manager.managed_department_id is not None for manager in managers):
        raise ManagerAssignmentConflict("A selected Manager is already assigned to a department.")
    for manager in managers:
        manager.managed_department_id = department.id
    db.commit()


def remove_manager(db: Session, department: Department, membership_id: uuid.UUID) -> bool:
    removed = db.scalar(
        update(OrganizationMembership)
        .where(
            OrganizationMembership.organization_id == department.organization_id,
            OrganizationMembership.managed_department_id == department.id,
            OrganizationMembership.id == membership_id,
        )
        .values(managed_department_id=None)
        .returning(OrganizationMembership.id)
    )
    db.commit()
    return removed is not None
