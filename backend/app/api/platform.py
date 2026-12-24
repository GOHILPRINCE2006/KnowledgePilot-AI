import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import require_platform_admin, require_super_admin
from app.db.session import get_db
from app.models.organization import OrganizationRole, OrganizationStatus
from app.models.organization_invitation import InvitationStatus
from app.models.user import User
from app.schemas.invitation import InvitationListResponse, InvitationRead
from app.schemas.organization import (
    OrganizationCreateRequest,
    OrganizationListResponse,
    OrganizationMemberCreateRequest,
    OrganizationMemberListResponse,
    OrganizationMembershipRead,
    OrganizationMemberUpdateRequest,
    OrganizationRead,
    OrganizationStatusUpdateRequest,
    OrganizationUpdateRequest,
)
from app.schemas.organization_settings import (
    OrganizationSettingsRead,
    OrganizationSettingsUpdateRequest,
)
from app.schemas.user import (
    AdminCreateRequest,
    AdminStatusUpdateRequest,
    UserRead,
)
from app.services.organization import (
    add_organization_member,
    create_organization,
    get_organization_by_id,
    get_organization_member_count,
    InvalidOrganizationSlugError,
    list_organization_members,
    list_organizations,
    MembershipAlreadyExistsError,
    MembershipNotFoundError,
    OrganizationNotFoundError,
    OrganizationSlugAlreadyExistsError,
    PasswordRequiredError,
    remove_organization_member,
    update_organization,
    update_organization_member,
    update_organization_status,
)
from app.services.invitation import list_organization_invitations
from app.services.organization_settings import (
    get_or_create_organization_settings,
    update_organization_settings,
)
from app.services.platform_admin import (
    create_admin_account,
    EmailAlreadyExistsError,
    list_platform_users,
    RoleOperationForbiddenError,
    update_admin_status,
    UserNotFoundError,
)

router = APIRouter(prefix="/platform", tags=["platform"])


def _to_organization_read(organization: object, member_count: int) -> OrganizationRead:
    org_read = OrganizationRead.model_validate(organization)
    org_read.member_count = member_count
    return org_read


@router.get("/users", response_model=list[UserRead])
def get_platform_users(
    _current_admin: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> list[UserRead]:
    """List platform administrator accounts (SUPER_ADMIN and ADMIN)."""
    users = list_platform_users(db)
    return [UserRead.model_validate(user) for user in users]


@router.post(
    "/admins",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
)
def create_admin(
    payload: AdminCreateRequest,
    _current_super_admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> UserRead:
    """Create a restricted platform ADMIN account (SUPER_ADMIN only)."""
    try:
        admin_user = create_admin_account(
            db,
            full_name=payload.full_name,
            email=payload.email,
            password=payload.password,
            must_change_password=payload.must_change_password,
        )
    except EmailAlreadyExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    return UserRead.model_validate(admin_user)


@router.patch("/admins/{admin_id}/status", response_model=UserRead)
def set_admin_status(
    admin_id: uuid.UUID,
    payload: AdminStatusUpdateRequest,
    _current_super_admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> UserRead:
    """Activate or deactivate a platform ADMIN account (SUPER_ADMIN only)."""
    try:
        updated_user = update_admin_status(
            db,
            admin_id=admin_id,
            is_active=payload.is_active,
        )
    except UserNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except RoleOperationForbiddenError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc

    return UserRead.model_validate(updated_user)


@router.get("/organizations", response_model=OrganizationListResponse)
def get_platform_organizations(
    search: str | None = Query(default=None, max_length=150),
    status_filter: OrganizationStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    _current_admin: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> OrganizationListResponse:
    """List organizations with search, status filtering, and pagination."""
    items, total = list_organizations(
        db,
        search=search,
        status=status_filter,
        limit=limit,
        offset=offset,
    )
    return OrganizationListResponse(
        items=[_to_organization_read(org, count) for org, count in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/organizations",
    response_model=OrganizationRead,
    status_code=status.HTTP_201_CREATED,
)
def create_platform_organization(
    payload: OrganizationCreateRequest,
    current_admin: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> OrganizationRead:
    """Create a new organization (accessible to SUPER_ADMIN and ADMIN)."""
    initial_owner = (
        payload.initial_owner.model_dump()
        if payload.initial_owner is not None
        else None
    )
    try:
        organization, member_count = create_organization(
            db,
            name=payload.name,
            slug=payload.slug,
            description=payload.description,
            contact_email=payload.contact_email,
            domain=payload.domain,
            created_by_id=current_admin.id,
            initial_owner=initial_owner,
        )
    except InvalidOrganizationSlugError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except OrganizationSlugAlreadyExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except PasswordRequiredError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    return _to_organization_read(organization, member_count)


@router.get("/organizations/{org_id}", response_model=OrganizationRead)
def get_platform_organization(
    org_id: uuid.UUID,
    _current_admin: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> OrganizationRead:
    """Retrieve a single organization by ID."""
    organization = get_organization_by_id(db, org_id)
    if organization is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization not found.",
        )
    member_count = get_organization_member_count(db, organization.id)
    return _to_organization_read(organization, member_count)


@router.patch("/organizations/{org_id}", response_model=OrganizationRead)
def edit_platform_organization(
    org_id: uuid.UUID,
    payload: OrganizationUpdateRequest,
    _current_admin: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> OrganizationRead:
    """Update organization metadata (accessible to SUPER_ADMIN and ADMIN)."""
    updates = payload.model_dump(exclude_unset=True)
    try:
        organization, member_count = update_organization(
            db,
            organization_id=org_id,
            updates=updates,
        )
    except OrganizationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except InvalidOrganizationSlugError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except OrganizationSlugAlreadyExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    return _to_organization_read(organization, member_count)


@router.patch("/organizations/{org_id}/status", response_model=OrganizationRead)
def set_platform_organization_status(
    org_id: uuid.UUID,
    payload: OrganizationStatusUpdateRequest,
    _current_super_admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> OrganizationRead:
    """Activate or suspend an organization (SUPER_ADMIN only)."""
    try:
        organization, member_count = update_organization_status(
            db,
            organization_id=org_id,
            status=payload.status,
            reason=payload.reason,
        )
    except OrganizationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    return _to_organization_read(organization, member_count)


@router.get(
    "/organizations/{org_id}/settings",
    response_model=OrganizationSettingsRead,
)
def get_platform_organization_settings(
    org_id: uuid.UUID,
    _current_admin: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> OrganizationSettingsRead:
    """Retrieve profile and policy settings for any organization (SUPER_ADMIN and ADMIN)."""
    try:
        settings = get_or_create_organization_settings(db, org_id)
    except OrganizationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    return OrganizationSettingsRead.model_validate(settings)


@router.patch(
    "/organizations/{org_id}/settings",
    response_model=OrganizationSettingsRead,
)
def edit_platform_organization_settings(
    org_id: uuid.UUID,
    payload: OrganizationSettingsUpdateRequest,
    _current_admin: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> OrganizationSettingsRead:
    """Update profile and policy settings for any organization (SUPER_ADMIN and ADMIN)."""
    updates = payload.model_dump(exclude_unset=True)
    try:
        settings = update_organization_settings(
            db,
            organization_id=org_id,
            updates=updates,
        )
    except OrganizationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    return OrganizationSettingsRead.model_validate(settings)


@router.get(
    "/organizations/{org_id}/members",
    response_model=OrganizationMemberListResponse,
)
def get_platform_organization_members(
    org_id: uuid.UUID,
    role: OrganizationRole | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    search: str | None = Query(default=None, max_length=150),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    _current_admin: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> OrganizationMemberListResponse:
    """List member accounts belonging to an organization."""
    try:
        memberships, total = list_organization_members(
            db,
            organization_id=org_id,
            role=role,
            is_active=is_active,
            search=search,
            limit=limit,
            offset=offset,
        )
    except OrganizationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    return OrganizationMemberListResponse(
        items=[OrganizationMembershipRead.model_validate(m) for m in memberships],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/organizations/{org_id}/members",
    response_model=OrganizationMembershipRead,
    status_code=status.HTTP_201_CREATED,
)
def add_platform_organization_member(
    org_id: uuid.UUID,
    payload: OrganizationMemberCreateRequest,
    current_admin: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> OrganizationMembershipRead:
    """Create a unified user or attach an existing user to an organization."""
    try:
        membership = add_organization_member(
            db,
            organization_id=org_id,
            full_name=payload.full_name,
            email=payload.email,
            password=payload.password,
            role=payload.role,
            must_change_password=payload.must_change_password,
            invited_by=current_admin.id,
        )
    except OrganizationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except MembershipAlreadyExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except PasswordRequiredError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    return OrganizationMembershipRead.model_validate(membership)


@router.patch(
    "/organizations/{org_id}/members/{membership_id}",
    response_model=OrganizationMembershipRead,
)
def edit_platform_organization_member(
    org_id: uuid.UUID,
    membership_id: uuid.UUID,
    payload: OrganizationMemberUpdateRequest,
    _current_admin: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> OrganizationMembershipRead:
    """Update an organization member's role or active status."""
    try:
        membership = update_organization_member(
            db,
            organization_id=org_id,
            membership_id=membership_id,
            role=payload.role,
            is_active=payload.is_active,
        )
    except MembershipNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    return OrganizationMembershipRead.model_validate(membership)


@router.delete(
    "/organizations/{org_id}/members/{membership_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def delete_platform_organization_member(
    org_id: uuid.UUID,
    membership_id: uuid.UUID,
    _current_admin: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> Response:
    """Remove a membership from an organization."""
    try:
        remove_organization_member(
            db,
            organization_id=org_id,
            membership_id=membership_id,
        )
    except MembershipNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/organizations/{org_id}/invitations",
    response_model=InvitationListResponse,
)
def get_platform_organization_invitations(
    org_id: uuid.UUID,
    status_filter: InvitationStatus | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None, max_length=150),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    _current_admin: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> InvitationListResponse:
    """List email invitations for any organization (SUPER_ADMIN and ADMIN)."""
    try:
        invitations, total = list_organization_invitations(
            db,
            organization_id=org_id,
            status_filter=status_filter,
            search=search,
            limit=limit,
            offset=offset,
        )
    except OrganizationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    return InvitationListResponse(
        items=[InvitationRead.model_validate(inv) for inv in invitations],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/activity")
def get_platform_activity(
    _current_admin: User = Depends(require_platform_admin),
) -> None:
    """Deferred until platform audit logging is implemented."""
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail="Platform activity logging is not yet implemented; deferred to a future task.",
    )
