import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import OrgContext, get_current_org_context, require_org_owner
from app.db.session import get_db
from app.models.department import Department
from app.models.organization import OrganizationRole
from app.schemas.department import (
    DepartmentCreateRequest,
    DepartmentListResponse,
    DepartmentManagerAssignment,
    DepartmentManagerRead,
    DepartmentManagersRead,
    DepartmentMemberListResponse,
    DepartmentMemberRead,
    DepartmentRead,
    DepartmentUpdateRequest,
)
from app.services import department as service

router = APIRouter(prefix="/org/departments", tags=["departments"])


def _lookup(db: Session, context: OrgContext, department_id: uuid.UUID) -> Department:
    department = service.get_department(db, context.organization.id, department_id)
    if department is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Department not found.")
    return department


def _save(db: Session, department: Department) -> DepartmentRead:
    try:
        return DepartmentRead.model_validate(service.save_department(db, department))
    except service.DuplicateDepartmentName:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "A department with this name already exists."
        ) from None


def _managed_department(
    department_id: uuid.UUID,
    context: OrgContext = Depends(get_current_org_context),
    db: Session = Depends(get_db),
) -> Department:
    department = _lookup(db, context, department_id)
    # Keep the assignment and department status stable through the roster operation.
    db.refresh(department, with_for_update={"read": True})
    db.refresh(context.membership, attribute_names=["role", "managed_department_id", "is_active"],
               with_for_update={"read": True})
    if not context.membership.is_active or not context.can_manage_department(department):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You cannot manage this department.")
    return department


@router.get("/{department_id}/members")
def list_department_members(
    department: Department = Depends(_managed_department),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> DepartmentMemberListResponse:
    items, total = service.list_department_members(db, department, limit=limit, offset=offset)
    return DepartmentMemberListResponse(
        organization_id=department.organization_id, department_id=department.id,
        items=[DepartmentMemberRead.model_validate(item) for item in items],
        total=total, limit=limit, offset=offset,
    )


@router.get("/{department_id}/members/me")
def read_my_department_membership(
    department_id: uuid.UUID,
    context: OrgContext = Depends(get_current_org_context),
    db: Session = Depends(get_db),
) -> DepartmentMemberRead:
    """Read only the signed-in employee's live membership, not the private roster."""
    department = _lookup(db, context, department_id)
    member = service.get_employee_membership(db, department, context.user.id)
    if member is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Department membership not found.")
    return DepartmentMemberRead.model_validate(member)


@router.delete("/{department_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_department_employee(
    user_id: uuid.UUID,
    department: Department = Depends(_managed_department),
    db: Session = Depends(get_db),
) -> None:
    if not service.remove_department_employee(db, department, user_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Employee membership not found.")


@router.post("", status_code=status.HTTP_201_CREATED)
def create_department(
    payload: DepartmentCreateRequest,
    context: OrgContext = Depends(require_org_owner),
    db: Session = Depends(get_db),
) -> DepartmentRead:
    department = Department(
        organization_id=context.organization.id, name=payload.name, description=payload.description
    )
    return _save(db, department)


@router.get("")
def list_departments(
    is_active: bool | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    context: OrgContext = Depends(get_current_org_context),
    db: Session = Depends(get_db),
) -> DepartmentListResponse:
    items, total = service.list_departments(
        db, organization_id=context.organization.id, is_active=is_active, limit=limit, offset=offset
    )
    return DepartmentListResponse(
        items=[DepartmentRead.model_validate(item) for item in items],
        total=total, limit=limit, offset=offset,
    )


@router.get("/{department_id}")
def read_department(
    department_id: uuid.UUID,
    context: OrgContext = Depends(get_current_org_context),
    db: Session = Depends(get_db),
) -> DepartmentRead:
    return DepartmentRead.model_validate(_lookup(db, context, department_id))


@router.patch("/{department_id}")
def update_department(
    department_id: uuid.UUID,
    payload: DepartmentUpdateRequest,
    context: OrgContext = Depends(require_org_owner),
    db: Session = Depends(get_db),
) -> DepartmentRead:
    department = _lookup(db, context, department_id)
    if payload.name is not None:
        department.name = payload.name
    if "description" in payload.model_fields_set:
        department.description = payload.description
    return _save(db, department)


@router.patch("/{department_id}/deactivate")
def deactivate_department(
    department_id: uuid.UUID,
    context: OrgContext = Depends(require_org_owner),
    db: Session = Depends(get_db),
) -> DepartmentRead:
    """Deactivate without deleting the department or releasing its name."""
    department = _lookup(db, context, department_id)
    department.is_active = False
    return _save(db, department)


def _managers(
    db: Session, context: OrgContext, department: Department, *, available: bool = False
) -> DepartmentManagersRead:
    owner = context.membership.role == OrganizationRole.OWNER
    return DepartmentManagersRead(
        organization_id=department.organization_id,
        department_id=department.id,
        items=[
            DepartmentManagerRead(
                membership_id=row.membership_id, full_name=row.full_name,
                email=row.email if owner else None,
            )
            for row in service.list_managers(db, department, available=available)
        ],
    )


@router.get("/{department_id}/managers/available")
def available_managers(
    department_id: uuid.UUID,
    context: OrgContext = Depends(require_org_owner),
    db: Session = Depends(get_db),
) -> DepartmentManagersRead:
    return _managers(db, context, _lookup(db, context, department_id), available=True)


@router.get("/{department_id}/managers")
def assigned_managers(
    department_id: uuid.UUID,
    context: OrgContext = Depends(get_current_org_context),
    db: Session = Depends(get_db),
) -> DepartmentManagersRead:
    return _managers(db, context, _lookup(db, context, department_id))


@router.post("/{department_id}/managers", status_code=status.HTTP_201_CREATED)
def assign_managers(
    department_id: uuid.UUID,
    payload: DepartmentManagerAssignment,
    context: OrgContext = Depends(require_org_owner),
    db: Session = Depends(get_db),
) -> DepartmentManagersRead:
    department = _lookup(db, context, department_id)
    try:
        service.assign_managers(db, department, payload.membership_ids)
    except service.ManagerAssignmentConflict as exc:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    return _managers(db, context, department)


@router.delete("/{department_id}/managers/{membership_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_manager(
    department_id: uuid.UUID,
    membership_id: uuid.UUID,
    context: OrgContext = Depends(require_org_owner),
    db: Session = Depends(get_db),
) -> None:
    if not service.remove_manager(db, _lookup(db, context, department_id), membership_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Manager assignment not found.")
