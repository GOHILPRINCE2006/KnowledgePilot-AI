import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.core.security import (
    generate_invitation_token,
    hash_invitation_token,
    hash_password,
    PASSWORD_MAX_LENGTH,
    verify_password,
    verify_invitation_token,
)
from app.models.department import Department, DepartmentMembership
from app.models.organization import (
    Organization,
    OrganizationMembership,
    OrganizationRole,
    OrganizationStatus,
)
from app.models.organization_invitation import (
    InvitationStatus,
    OrganizationInvitation,
)
from app.models.organization_settings import OrganizationSettings
from app.models.user import PlatformRole, User, normalize_email
from app.services.auth import get_user_by_email
from app.services.email import (
    build_invitation_url,
    EmailMessage,
    render_organization_invitation_email,
)
from app.services.organization import (
    check_management_role,
    get_organization_by_id,
    MembershipAlreadyExistsError,
    OrganizationAccountInactiveError,
    OrganizationNotFoundError,
    OrganizationRoleForbiddenError,
    OrganizationSuspendedError,
)
from app.services.organization_settings import get_or_create_organization_settings


class InvitationNotFoundError(Exception):
    """Raised when an invitation cannot be found or its token is invalid."""


class DuplicateInvitationError(Exception):
    """Raised when a pending invitation already exists for the email in the org."""


class InvitationAlreadyAcceptedError(Exception):
    """Raised when operating on an invitation that has already been accepted."""


class InvitationRevokedError(Exception):
    """Raised when operating on a revoked invitation."""


class InvitationExpiredError(Exception):
    """Raised when attempting to accept an expired invitation."""


class InvitationsDisabledError(Exception):
    """Raised when organization settings forbid member invitations."""


class OnboardingDetailsRequiredError(Exception):
    """Raised when a new user accepts an invitation without full_name or password."""


class PasswordPolicyError(Exception):
    """Raised when a new user's password violates the organization's password policy."""


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _expire_stale_pending_invitations(
    db: Session,
    *,
    organization_id: uuid.UUID,
    email: str | None = None,
    department_id: uuid.UUID | None = None,
) -> None:
    now = _now_utc()
    stmt = (
        update(OrganizationInvitation)
        .where(
            OrganizationInvitation.organization_id == organization_id,
            OrganizationInvitation.status == InvitationStatus.PENDING,
            OrganizationInvitation.expires_at <= now,
        )
        .values(status=InvitationStatus.EXPIRED, updated_at=now)
    )
    if email is not None:
        stmt = stmt.where(OrganizationInvitation.email == normalize_email(email))
    if department_id is not None:
        stmt = stmt.where(OrganizationInvitation.department_id == department_id)
    db.execute(stmt)


def validate_new_user_password_policy(
    password: str, settings: OrganizationSettings
) -> None:
    if not password or not password.strip():
        raise PasswordPolicyError("Password cannot be empty or whitespace.")
    errors: list[str] = []
    if len(password) < settings.password_min_length:
        errors.append(
            f"at least {settings.password_min_length} characters long"
        )
    if len(password) > PASSWORD_MAX_LENGTH:
        errors.append(f"at most {PASSWORD_MAX_LENGTH} characters long")
    if settings.require_uppercase and not any(ch.isupper() for ch in password):
        errors.append("at least one uppercase letter")
    if settings.require_number and not any(ch.isdigit() for ch in password):
        errors.append("at least one number")
    if settings.require_special_character and not any(
        not ch.isalnum() for ch in password
    ):
        errors.append("at least one special character")

    if errors:
        raise PasswordPolicyError(
            "Password does not meet organization policy: must contain "
            + ", ".join(errors)
            + "."
        )


def _compose_invitation_email(
    *,
    invitation: OrganizationInvitation,
    organization: Organization,
    inviter_name: str,
    plaintext_token: str,
) -> EmailMessage:
    invitation_url = build_invitation_url(plaintext_token)
    return render_organization_invitation_email(
        to_email=invitation.email,
        organization_name=organization.name,
        inviter_name=inviter_name,
        role=invitation.role.name.title() + (
            f" in {invitation.department.name}" if invitation.department else ""
        ),
        invitation_url=invitation_url,
        expires_at=invitation.expires_at,
    )


def invitation_scope(
    db: Session, actor: OrganizationMembership, requested: uuid.UUID | None = None,
) -> uuid.UUID | None:
    """A Manager's department comes from their membership, never from the request."""
    check_management_role(actor.role)
    if actor.role == OrganizationRole.MANAGER:
        assigned = actor.managed_department_id
        if assigned is None or (requested is not None and requested != assigned):
            raise OrganizationRoleForbiddenError("You can invite only into your assigned department.")
        requested = assigned
    if requested is not None:
        _authorize_department(db, actor.organization_id, requested, actor.user_id)
    return requested


def _authorize_department(
    db: Session, organization_id: uuid.UUID, department_id: uuid.UUID, inviter_id: uuid.UUID | None,
) -> None:
    # Recheck the current assignment, including when a recipient consumes an older link.
    authorized = db.scalar(
        select(Department.id)
        .join(OrganizationMembership, OrganizationMembership.organization_id == Department.organization_id)
        .join(OrganizationMembership.user)
        .where(
            Department.id == department_id, Department.organization_id == organization_id,
            Department.is_active.is_(True), OrganizationMembership.user_id == inviter_id,
            OrganizationMembership.is_active.is_(True), User.is_active.is_(True),
            (OrganizationMembership.role == OrganizationRole.OWNER) | (
                (OrganizationMembership.role == OrganizationRole.MANAGER)
                & (OrganizationMembership.managed_department_id == Department.id)
            ),
        )
        .with_for_update(read=True)
    )
    if authorized is None:
        raise OrganizationRoleForbiddenError("This department invitation is not authorized.")


def _check_invitation_access(
    db: Session, actor: OrganizationMembership, invitation: OrganizationInvitation,
) -> None:
    if actor.role == OrganizationRole.MANAGER:
        if invitation.department_id is None or invitation.role != OrganizationRole.EMPLOYEE:
            raise OrganizationRoleForbiddenError("Only an Owner can manage this invitation.")
        invitation_scope(db, actor, invitation.department_id)


def create_invitation(
    db: Session,
    *,
    organization_id: uuid.UUID,
    inviter: User,
    email: str,
    role: OrganizationRole,
    actor_membership: OrganizationMembership,
    department_id: uuid.UUID | None = None,
    enforce_invite_setting: bool = False,
) -> tuple[OrganizationInvitation, EmailMessage]:
    """Create a pending organization invitation and prepare its outbound email."""
    actor_org_role = actor_membership.role
    check_management_role(actor_org_role)
    organization = get_organization_by_id(db, organization_id)
    if organization is None:
        raise OrganizationNotFoundError("Organization not found.")
    if organization.status != OrganizationStatus.ACTIVE:
        raise OrganizationSuspendedError("Organization is suspended.")

    if (actor_org_role == OrganizationRole.MANAGER or department_id is not None) and role != OrganizationRole.EMPLOYEE:
        raise OrganizationRoleForbiddenError("Department invitations must be for Employees.")

    if enforce_invite_setting:
        org_settings = get_or_create_organization_settings(db, organization.id)
        if not org_settings.allow_member_invites:
            raise InvitationsDisabledError(
                "Member invitations are currently disabled in organization settings."
            )

    department_id = invitation_scope(db, actor_membership, department_id)
    normalized_email = normalize_email(email)

    existing_user = get_user_by_email(db, normalized_email)
    if existing_user is not None:
        membership = db.scalar(
            select(OrganizationMembership).where(
                OrganizationMembership.organization_id == organization.id,
                OrganizationMembership.user_id == existing_user.id,
            )
        )
        if membership is not None and department_id is not None:
            if membership.role != OrganizationRole.EMPLOYEE or not membership.is_active:
                raise OrganizationRoleForbiddenError("Only active Employees can join a department.")
            if db.get(DepartmentMembership, (department_id, existing_user.id)) is not None:
                raise MembershipAlreadyExistsError("This employee already belongs to this department.")
        elif membership is not None and membership.is_active:
            raise MembershipAlreadyExistsError(
                "This user is already an active member of the organization."
            )

    _expire_stale_pending_invitations(
        db, organization_id=organization.id, email=normalized_email, department_id=department_id
    )

    existing_pending = db.scalar(
        select(OrganizationInvitation).where(
            OrganizationInvitation.organization_id == organization.id,
            OrganizationInvitation.email == normalized_email,
            OrganizationInvitation.department_id == department_id,
            OrganizationInvitation.status == InvitationStatus.PENDING,
        )
    )
    if existing_pending is not None:
        db.commit()
        raise DuplicateInvitationError(
            "A pending invitation already exists for this email in the organization."
        )

    settings = get_settings()
    plaintext_token, token_hash = generate_invitation_token()
    expires_at = _now_utc() + timedelta(hours=settings.invitation_expire_hours)

    invitation = OrganizationInvitation(
        organization_id=organization.id,
        department_id=department_id,
        email=normalized_email,
        role=role,
        invited_by=inviter.id,
        invitation_token_hash=token_hash,
        status=InvitationStatus.PENDING,
        expires_at=expires_at,
    )
    db.add(invitation)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise DuplicateInvitationError(
            "A pending invitation already exists for this email in the organization."
        ) from exc

    db.refresh(invitation)
    email_message = _compose_invitation_email(
        invitation=invitation,
        organization=organization,
        inviter_name=inviter.full_name,
        plaintext_token=plaintext_token,
    )
    return invitation, email_message


def list_organization_invitations(
    db: Session,
    *,
    organization_id: uuid.UUID,
    department_id: uuid.UUID | None = None,
    status_filter: InvitationStatus | None = None,
    search: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[OrganizationInvitation], int]:
    """List invitations for an organization with optional status and email filters."""
    if get_organization_by_id(db, organization_id) is None:
        raise OrganizationNotFoundError("Organization not found.")

    _expire_stale_pending_invitations(db, organization_id=organization_id, department_id=department_id)
    filters = [OrganizationInvitation.organization_id == organization_id]
    if department_id is not None:
        filters.append(OrganizationInvitation.department_id == department_id)
    if status_filter is not None:
        filters.append(OrganizationInvitation.status == status_filter)
    if search and search.strip():
        escaped = (
            search.strip()
            .lower()
            .replace("\\", "\\\\")
            .replace("%", "\\%")
            .replace("_", "\\_")
        )
        filters.append(OrganizationInvitation.email.like(f"%{escaped}%", escape="\\"))

    count_stmt = select(func.count(OrganizationInvitation.id)).where(*filters)
    total = int(db.scalar(count_stmt) or 0)

    items_stmt = (
        select(OrganizationInvitation)
        .options(joinedload(OrganizationInvitation.department))
        .where(*filters)
        .order_by(OrganizationInvitation.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    items = list(db.scalars(items_stmt).all())
    db.commit()
    return items, total


def resend_invitation(
    db: Session,
    *,
    organization_id: uuid.UUID,
    invitation_id: uuid.UUID,
    actor: User,
    actor_membership: OrganizationMembership,
) -> tuple[OrganizationInvitation, EmailMessage]:
    """Rotate an invitation token, extend expiration, and prepare a resend email."""
    check_management_role(actor_membership.role)
    invitation = db.scalar(
        select(OrganizationInvitation)
        .with_for_update(of=OrganizationInvitation)
        .options(joinedload(OrganizationInvitation.organization))
        .where(
            OrganizationInvitation.id == invitation_id,
            OrganizationInvitation.organization_id == organization_id,
        )
    )
    if invitation is None:
        raise InvitationNotFoundError("Invitation not found.")

    _check_invitation_access(db, actor_membership, invitation)
    if invitation.department_id and actor_membership.role == OrganizationRole.OWNER:
        invitation_scope(db, actor_membership, invitation.department_id)
    settings_row = db.get(OrganizationSettings, organization_id)
    if settings_row and not settings_row.allow_member_invites:
        raise OrganizationRoleForbiddenError("Member invitations are currently disabled.")

    if invitation.status == InvitationStatus.ACCEPTED:
        raise InvitationAlreadyAcceptedError(
            "Invitation has already been accepted and cannot be resent."
        )
    if invitation.status == InvitationStatus.REVOKED:
        raise InvitationRevokedError(
            "Invitation has been revoked and cannot be resent."
        )
    if invitation.organization.status != OrganizationStatus.ACTIVE:
        raise OrganizationSuspendedError("Organization is suspended.")

    settings = get_settings()
    plaintext_token, token_hash = generate_invitation_token()
    invitation.invitation_token_hash = token_hash
    invitation.status = InvitationStatus.PENDING
    invitation.expires_at = _now_utc() + timedelta(
        hours=settings.invitation_expire_hours
    )
    invitation.invited_by = actor.id

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise DuplicateInvitationError(
            "Another pending invitation already exists for this email."
        ) from exc

    db.refresh(invitation)
    email_message = _compose_invitation_email(
        invitation=invitation,
        organization=invitation.organization,
        inviter_name=actor.full_name,
        plaintext_token=plaintext_token,
    )
    return invitation, email_message


def revoke_invitation(
    db: Session,
    *,
    organization_id: uuid.UUID,
    invitation_id: uuid.UUID,
    actor_membership: OrganizationMembership,
) -> OrganizationInvitation:
    """Revoke a pending or expired invitation."""
    check_management_role(actor_membership.role)
    invitation = db.scalar(
        select(OrganizationInvitation).with_for_update().where(
            OrganizationInvitation.id == invitation_id,
            OrganizationInvitation.organization_id == organization_id,
        )
    )
    if invitation is None:
        raise InvitationNotFoundError("Invitation not found.")

    _check_invitation_access(db, actor_membership, invitation)

    if invitation.status == InvitationStatus.ACCEPTED:
        raise InvitationAlreadyAcceptedError(
            "Invitation has already been accepted and cannot be revoked."
        )
    if invitation.status == InvitationStatus.REVOKED:
        raise InvitationRevokedError("Invitation is already revoked.")

    invitation.status = InvitationStatus.REVOKED
    invitation.revoked_at = _now_utc()
    db.commit()
    db.refresh(invitation)
    return invitation


def get_invitation_preview(
    db: Session, *, token: str
) -> tuple[OrganizationInvitation, Organization, bool]:
    """Resolve an invitation token for read-only onboarding preview."""
    token_hash = hash_invitation_token(token)
    invitation = db.scalar(
        select(OrganizationInvitation)
        .options(joinedload(OrganizationInvitation.organization))
        .where(OrganizationInvitation.invitation_token_hash == token_hash)
        .with_for_update(of=OrganizationInvitation)
    )
    if invitation is None or not verify_invitation_token(
        token, invitation.invitation_token_hash
    ):
        raise InvitationNotFoundError("Invalid invitation token.")

    now = _now_utc()
    if (
        invitation.status == InvitationStatus.PENDING
        and invitation.expires_at <= now
    ):
        invitation.status = InvitationStatus.EXPIRED
        db.commit()
        db.refresh(invitation)

    existing_user = get_user_by_email(db, invitation.email)
    requires_account_setup = existing_user is None
    return invitation, invitation.organization, requires_account_setup


def accept_invitation(
    db: Session,
    *,
    token: str,
    recipient: User | None,
    full_name: str | None = None,
    password: str | None = None,
) -> tuple[User, OrganizationMembership, bool]:
    """Accept an invitation transactionally, preventing concurrent replay attacks."""
    token_hash = hash_invitation_token(token)
    invitation = db.scalar(
        select(OrganizationInvitation)
        .where(OrganizationInvitation.invitation_token_hash == token_hash)
        .with_for_update()
    )
    if invitation is None or not verify_invitation_token(
        token, invitation.invitation_token_hash
    ):
        raise InvitationNotFoundError("Invalid invitation token.")

    now = _now_utc()
    if invitation.status == InvitationStatus.ACCEPTED:
        raise InvitationAlreadyAcceptedError(
            "Invitation has already been accepted."
        )
    if invitation.status == InvitationStatus.REVOKED:
        raise InvitationRevokedError("Invitation has been revoked.")
    if (
        invitation.status == InvitationStatus.EXPIRED
        or invitation.expires_at <= now
    ):
        invitation.status = InvitationStatus.EXPIRED
        db.commit()
        raise InvitationExpiredError("Invitation has expired.")

    organization = get_organization_by_id(db, invitation.organization_id)
    if organization is None:
        raise OrganizationNotFoundError("Organization not found.")
    if organization.status != OrganizationStatus.ACTIVE:
        raise OrganizationSuspendedError("Organization is suspended.")

    if invitation.department_id is not None:
        _authorize_department(db, organization.id, invitation.department_id, invitation.invited_by)

    existing_user = get_user_by_email(db, invitation.email)
    if recipient is not None and (existing_user is None or recipient.id != existing_user.id):
        raise OrganizationRoleForbiddenError("Sign out and use the invited email address.")
    if existing_user is not None and recipient is None:
        if not password or not verify_password(password, existing_user.password_hash):
            raise OrganizationRoleForbiddenError("Verify the invited account to accept this invitation.")
    created_new_account = False

    try:
        if existing_user is not None:
            if not existing_user.is_active:
                raise OrganizationAccountInactiveError("Account is deactivated.")

            existing_membership = db.scalar(
                select(OrganizationMembership).where(
                    OrganizationMembership.organization_id == organization.id,
                    OrganizationMembership.user_id == existing_user.id,
                ).with_for_update()
            )
            if existing_membership is not None and invitation.department_id is not None:
                if not existing_membership.is_active or existing_membership.role != OrganizationRole.EMPLOYEE:
                    raise MembershipAlreadyExistsError("This membership is not eligible for the department.")
                membership = existing_membership
            elif existing_membership is not None:
                if existing_membership.is_active:
                    raise MembershipAlreadyExistsError(
                        "You are already an active member of this organization."
                    )
                # The target may have become an Owner since the invitation was sent.
                if existing_membership.role == OrganizationRole.OWNER:
                    inviter_role = db.scalar(
                        select(OrganizationMembership.role).where(
                            OrganizationMembership.organization_id == organization.id,
                            OrganizationMembership.user_id == invitation.invited_by,
                            OrganizationMembership.is_active.is_(True),
                        )
                    )
                    if inviter_role != OrganizationRole.OWNER:
                        raise MembershipAlreadyExistsError(
                            "An Owner must re-invite this inactive Owner."
                        )
                existing_membership.is_active = True
                existing_membership.role = invitation.role
                existing_membership.invited_by = invitation.invited_by
                membership = existing_membership
            else:
                membership = OrganizationMembership(
                    organization_id=organization.id,
                    user_id=existing_user.id,
                    role=invitation.role,
                    invited_by=invitation.invited_by,
                    is_active=True,
                )
                db.add(membership)
            user = existing_user
        else:
            if not full_name or len(full_name.strip()) < 2 or not password:
                raise OnboardingDetailsRequiredError(
                    "Full name and password are required to create a new account."
                )
            org_settings = db.get(OrganizationSettings, organization.id)
            if org_settings is None:
                org_settings = OrganizationSettings(
                    organization_id=organization.id,
                    display_name=organization.name,
                )
            validate_new_user_password_policy(password, org_settings)

            user = User(
                full_name=full_name.strip(),
                email=invitation.email,
                password_hash=hash_password(password),
                platform_role=PlatformRole.NONE,
                is_active=True,
                is_verified=True,
                must_change_password=False,
            )
            db.add(user)
            db.flush()

            membership = OrganizationMembership(
                organization_id=organization.id,
                user_id=user.id,
                role=invitation.role,
                invited_by=invitation.invited_by,
                is_active=True,
            )
            db.add(membership)
            created_new_account = True

        if invitation.department_id is not None:
            db.flush()
            db.add(DepartmentMembership(
                organization_id=organization.id, department_id=invitation.department_id, user_id=user.id,
            ))
        invitation.status = InvitationStatus.ACCEPTED
        invitation.accepted_at = now
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise MembershipAlreadyExistsError(
            "The account or membership has changed. Refresh the invitation and try again."
        ) from exc
    except Exception:
        db.rollback()
        raise

    loaded_membership = db.scalar(
        select(OrganizationMembership)
        .options(joinedload(OrganizationMembership.user))
        .where(OrganizationMembership.id == membership.id)
    )
    assert loaded_membership is not None
    db.refresh(user)
    return user, loaded_membership, created_new_account
