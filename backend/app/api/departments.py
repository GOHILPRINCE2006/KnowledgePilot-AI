import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import OrgContext, get_current_org_context, require_org_owner
from app.db.session import get_db
from app.models.department import Department
from app.schemas.department import (
    DepartmentCreateRequest,
    DepartmentListResponse,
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
