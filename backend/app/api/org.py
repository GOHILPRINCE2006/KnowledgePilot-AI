import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_org_context, OrgContext, require_org_manager
from app.core.config import get_settings
from app.core.security import create_org_access_token
from app.db.session import get_db
from app.models.organization import OrganizationRole
from app.models.organization_invitation import InvitationStatus
from app.schemas.invitation import (
    InvitationCreateRequest,
    InvitationListResponse,
    InvitationRead,
)
from app.schemas.organization import (
    OrgAuthResponse,
    OrganizationMemberCreateRequest,
    OrganizationMemberListResponse,
    OrganizationMembershipRead,
    OrganizationMemberUpdateRequest,
    OrganizationRead,
    OrgLoginRequest,
    OrgSessionRead,
)
from app.schemas.organization_settings import (
    OrganizationSettingsRead,
    OrganizationSettingsUpdateRequest,
)
from app.schemas.user import MessageResponse, UserRead
from app.services.organization import (
    add_organization_member,
    authenticate_organization_user,
    get_organization_member_count,
    list_organization_members,
    MembershipAlreadyExistsError,
    MembershipNotFoundError,
    OrganizationAccountInactiveError,
    OrganizationNotFoundError,
    OrganizationRoleForbiddenError,
    OrganizationSelectionRequiredError,
    OrganizationSuspendedError,
    PasswordRequiredError,
    remove_organization_member,
    SelfModificationForbiddenError,
    update_organization_member,
)

from app.services.email import send_email_in_background
from app.services.invitation import (
    create_invitation,
    DuplicateInvitationError,
    InvitationAlreadyAcceptedError,
    InvitationNotFoundError,
    InvitationRevokedError,
    InvitationsDisabledError,
    invitation_scope,
    list_organization_invitations,
    resend_invitation,
    revoke_invitation,
)
from app.services.organization_settings import (
    get_or_create_organization_settings,
    update_organization_settings,
)

router = APIRouter(prefix="/org", tags=["organization"])


def _build_org_read(db: Session, org_context: OrgContext) -> OrganizationRead:
    org_read = OrganizationRead.model_validate(org_context.organization)
    org_read.member_count = get_organization_member_count(
        db, org_context.organization.id
    )
    return org_read


@router.post("/auth/login", response_model=OrgAuthResponse)
def org_login(
    payload: OrgLoginRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> OrgAuthResponse:
    """Authenticate a unified user into an organization and set an HTTP-only org JWT cookie."""
    try:
        auth_result = authenticate_organization_user(
            db,
            email=payload.email,
            password=payload.password,
            organization_slug=payload.organization_slug,
        )
    except OrganizationAccountInactiveError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except OrganizationSuspendedError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except OrganizationSelectionRequiredError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    if auth_result is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email, password, or organization",
        )

    user, organization, membership = auth_result
    settings = get_settings()
    token = create_org_access_token(
        subject=str(user.id),
        organization_id=str(organization.id),
        role=membership.role,
        session_version=user.session_version,
    )
    response.set_cookie(
        key=settings.org_auth_cookie_name,
        value=token,
        httponly=True,
        samesite=settings.auth_cookie_samesite,
        secure=settings.auth_cookie_secure,
        max_age=settings.jwt_expire_minutes * 60,
        path="/",
    )

    org_read = OrganizationRead.model_validate(organization)
    org_read.member_count = get_organization_member_count(db, organization.id)
    return OrgAuthResponse(
        message="Login successful",
        user=UserRead.model_validate(user),
        organization=org_read,
        membership=OrganizationMembershipRead.model_validate(membership),
    )


@router.post("/auth/logout", response_model=MessageResponse)
def org_logout(response: Response) -> MessageResponse:
    """Clear the organization authentication cookie."""
    settings = get_settings()
    response.delete_cookie(
        key=settings.org_auth_cookie_name,
        path="/",
        httponly=True,
        samesite=settings.auth_cookie_samesite,
        secure=settings.auth_cookie_secure,
    )
    return MessageResponse(message="Logged out successfully")


@router.get("/auth/me", response_model=OrgSessionRead)
def read_current_org_session(
    org_context: OrgContext = Depends(get_current_org_context),
    db: Session = Depends(get_db),
) -> OrgSessionRead:
    """Return the currently authenticated organization user session."""
    return OrgSessionRead(
        user=UserRead.model_validate(org_context.user),
        organization=_build_org_read(db, org_context),
        membership=OrganizationMembershipRead.model_validate(org_context.membership),
    )


@router.get("/settings", response_model=OrganizationSettingsRead)
def get_own_organization_settings(
    org_context: OrgContext = Depends(get_current_org_context),
    db: Session = Depends(get_db),
) -> OrganizationSettingsRead:
    """Retrieve settings for the authenticated user's organization (read-only for Employees)."""
    try:
        settings = get_or_create_organization_settings(
            db, org_context.organization.id
        )
    except OrganizationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    return OrganizationSettingsRead.model_validate(settings)


@router.patch("/settings", response_model=OrganizationSettingsRead)
def edit_own_organization_settings(
    payload: OrganizationSettingsUpdateRequest,
    org_context: OrgContext = Depends(require_org_manager),
    db: Session = Depends(get_db),
) -> OrganizationSettingsRead:
    """Update settings for the authenticated Owner or Manager's organization."""
    updates = payload.model_dump(exclude_unset=True)
    try:
        settings = update_organization_settings(
            db,
            organization_id=org_context.organization.id,
            updates=updates,
        )
    except OrganizationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    return OrganizationSettingsRead.model_validate(settings)


@router.get("/members", response_model=OrganizationMemberListResponse)
def list_own_organization_members(
    role: OrganizationRole | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    search: str | None = Query(default=None, max_length=150),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    org_context: OrgContext = Depends(require_org_manager),
    db: Session = Depends(get_db),
) -> OrganizationMemberListResponse:
    """List members belonging to the authenticated Owner or Manager's organization."""
    try:
        memberships, total = list_organization_members(
            db,
            organization_id=org_context.organization.id,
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
    "/members",
    response_model=OrganizationMembershipRead,
    status_code=status.HTTP_201_CREATED,
)
def add_own_organization_member(
    payload: OrganizationMemberCreateRequest,
    org_context: OrgContext = Depends(require_org_manager),
    db: Session = Depends(get_db),
) -> OrganizationMembershipRead:
    """Add a member to the authenticated Owner or Manager's organization."""
    try:
        membership = add_organization_member(
            db,
            organization_id=org_context.organization.id,
            full_name=payload.full_name,
            email=payload.email,
            password=payload.password,
            role=payload.role,
            must_change_password=payload.must_change_password,
            invited_by=org_context.user.id,
            actor_org_role=org_context.membership.role,
        )
    except OrganizationRoleForbiddenError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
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


@router.patch("/members/{membership_id}", response_model=OrganizationMembershipRead)
def update_own_organization_member(
    membership_id: uuid.UUID,
    payload: OrganizationMemberUpdateRequest,
    org_context: OrgContext = Depends(require_org_manager),
    db: Session = Depends(get_db),
) -> OrganizationMembershipRead:
    """Update a member's role or status inside the authenticated Owner or Manager's organization."""
    try:
        membership = update_organization_member(
            db,
            organization_id=org_context.organization.id,
            membership_id=membership_id,
            role=payload.role,
            is_active=payload.is_active,
            actor_user_id=org_context.user.id,
            actor_org_role=org_context.membership.role,
        )
    except OrganizationRoleForbiddenError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except MembershipNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except SelfModificationForbiddenError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return OrganizationMembershipRead.model_validate(membership)


@router.delete(
    "/members/{membership_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def remove_own_organization_member(
    membership_id: uuid.UUID,
    org_context: OrgContext = Depends(require_org_manager),
    db: Session = Depends(get_db),
) -> Response:
    """Remove a member from the authenticated Owner or Manager's organization."""
    try:
        remove_organization_member(
            db,
            organization_id=org_context.organization.id,
            membership_id=membership_id,
            actor_user_id=org_context.user.id,
            actor_org_role=org_context.membership.role,
        )
    except OrganizationRoleForbiddenError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except MembershipNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except SelfModificationForbiddenError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/invitations",
    response_model=InvitationRead,
    status_code=status.HTTP_201_CREATED,
)
def invite_own_organization_member(
    payload: InvitationCreateRequest,
    background_tasks: BackgroundTasks,
    org_context: OrgContext = Depends(require_org_manager),
    db: Session = Depends(get_db),
) -> InvitationRead:
    """Create an email invitation for the authenticated Owner or Manager's organization."""
    try:
        invitation, email_message = create_invitation(
            db,
            organization_id=org_context.organization.id,
            inviter=org_context.user,
            email=payload.email,
            role=payload.role,
            actor_membership=org_context.membership,
            department_id=payload.department_id,
            enforce_invite_setting=True,
        )
    except (OrganizationRoleForbiddenError, InvitationsDisabledError, OrganizationSuspendedError) as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except OrganizationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except (MembershipAlreadyExistsError, DuplicateInvitationError) as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    background_tasks.add_task(send_email_in_background, email_message)
    return InvitationRead.model_validate(invitation)


@router.get("/invitations", response_model=InvitationListResponse)
def list_own_organization_invitations(
    department_id: uuid.UUID | None = Query(default=None),
    status_filter: InvitationStatus | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None, max_length=150),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    org_context: OrgContext = Depends(require_org_manager),
    db: Session = Depends(get_db),
) -> InvitationListResponse:
    """List invitations for the authenticated Owner or Manager's organization."""
    try:
        invitations, total = list_organization_invitations(
            db,
            organization_id=org_context.organization.id,
            department_id=invitation_scope(db, org_context.membership, department_id),
            status_filter=status_filter,
            search=search,
            limit=limit,
            offset=offset,
        )
    except OrganizationRoleForbiddenError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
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


@router.post(
    "/invitations/{invitation_id}/resend",
    response_model=InvitationRead,
)
def resend_own_organization_invitation(
    invitation_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    org_context: OrgContext = Depends(require_org_manager),
    db: Session = Depends(get_db),
) -> InvitationRead:
    """Rotate token, extend expiration, and queue a resend email for an invitation."""
    try:
        invitation, email_message = resend_invitation(
            db,
            organization_id=org_context.organization.id,
            invitation_id=invitation_id,
            actor=org_context.user,
            actor_membership=org_context.membership,
        )
    except (OrganizationRoleForbiddenError, OrganizationSuspendedError) as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except InvitationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except (
        InvitationAlreadyAcceptedError,
        InvitationRevokedError,
        DuplicateInvitationError,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    background_tasks.add_task(send_email_in_background, email_message)
    return InvitationRead.model_validate(invitation)


@router.post(
    "/invitations/{invitation_id}/revoke",
    response_model=InvitationRead,
)
def revoke_own_organization_invitation(
    invitation_id: uuid.UUID,
    org_context: OrgContext = Depends(require_org_manager),
    db: Session = Depends(get_db),
) -> InvitationRead:
    """Revoke a pending or expired invitation for the authenticated organization."""
    try:
        invitation = revoke_invitation(
            db,
            organization_id=org_context.organization.id,
            invitation_id=invitation_id,
            actor_membership=org_context.membership,
        )
    except OrganizationRoleForbiddenError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except InvitationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except (InvitationAlreadyAcceptedError, InvitationRevokedError) as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    return InvitationRead.model_validate(invitation)
