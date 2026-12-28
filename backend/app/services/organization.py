import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, with_expression

from app.core.security import hash_password
from app.models.department import DepartmentMembership
from app.models.organization import (
    Organization,
    OrganizationMembership,
    OrganizationRole,
    OrganizationStatus,
    normalize_domain,
    normalize_slug,
)
from app.models.user import PlatformRole, User, normalize_email
from app.services.auth import authenticate_user, get_user_by_email


class OrganizationNotFoundError(Exception):
    """Raised when an organization cannot be found."""


class OrganizationSlugAlreadyExistsError(Exception):
    """Raised when an organization slug is already in use."""


class InvalidOrganizationSlugError(Exception):
    """Raised when a valid slug cannot be derived from the provided name or slug."""


class MembershipNotFoundError(Exception):
    """Raised when an organization membership cannot be found."""


class MembershipAlreadyExistsError(Exception):
    """Raised when a user is already a member of the organization."""


class PasswordRequiredError(Exception):
    """Raised when creating a brand-new user account without a password."""


class OrganizationSuspendedError(Exception):
    """Raised when attempting to sign into a suspended organization."""


class OrganizationAccountInactiveError(Exception):
    """Raised when a user account or organization membership is inactive."""


class OrganizationSelectionRequiredError(Exception):
    """Raised when a user belongs to multiple active organizations and did not specify one."""


class SelfModificationForbiddenError(Exception):
    """Raised when an organization member attempts to demote, deactivate, or remove themselves."""


class OrganizationRoleForbiddenError(Exception):
    """Raised when an actor lacks organization-level authority for the target role change."""


def check_management_role(actor_org_role: OrganizationRole | None) -> None:
    # Platform routes authorize separately and supply no organization role.
    if actor_org_role is not None and not actor_org_role.can_manage:
        raise OrganizationRoleForbiddenError(
            "Only organization Owners and Managers can perform this action."
        )


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _resolve_slug(name: str, slug: str | None) -> str:
    resolved = normalize_slug(slug if slug is not None else name)
    if len(resolved) < 2:
        raise InvalidOrganizationSlugError(
            "Organization slug must contain at least 2 alphanumeric characters."
        )
    if len(resolved) > 100:
        raise InvalidOrganizationSlugError(
            "Organization slug must not exceed 100 characters."
        )
    return resolved


def get_organization_by_id(
    db: Session, organization_id: uuid.UUID
) -> Organization | None:
    """Fetch an organization by primary key."""
    return db.get(Organization, organization_id)


def get_organization_by_slug(db: Session, slug: str) -> Organization | None:
    """Fetch an organization by normalized slug."""
    normalized = normalize_slug(slug)
    stmt = select(Organization).where(Organization.slug == normalized)
    return db.scalar(stmt)


def get_organization_member_count(
    db: Session, organization_id: uuid.UUID
) -> int:
    """Return the count of memberships belonging to an organization."""
    stmt = select(func.count(OrganizationMembership.id)).where(
        OrganizationMembership.organization_id == organization_id
    )
    return int(db.scalar(stmt) or 0)


def list_organizations(
    db: Session,
    *,
    search: str | None = None,
    status: OrganizationStatus | None = None,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[tuple[Organization, int]], int]:
    """List organizations with member counts, optional filtering, and pagination."""
    filters = []
    if status is not None:
        filters.append(Organization.status == status)
    if search and search.strip():
        pattern = f"%{_escape_like(search.strip().lower())}%"
        filters.append(
            or_(
                func.lower(Organization.name).like(pattern, escape="\\"),
                Organization.slug.like(pattern, escape="\\"),
                func.coalesce(Organization.domain, "").like(pattern, escape="\\"),
                func.coalesce(Organization.contact_email, "").like(
                    pattern, escape="\\"
                ),
            )
        )

    count_stmt = select(func.count(Organization.id))
    if filters:
        count_stmt = count_stmt.where(*filters)
    total = int(db.scalar(count_stmt) or 0)

    member_count_expr = func.count(OrganizationMembership.id).label("member_count")
    items_stmt = (
        select(Organization, member_count_expr)
        .outerjoin(
            OrganizationMembership,
            OrganizationMembership.organization_id == Organization.id,
        )
        .group_by(Organization.id)
        .order_by(Organization.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    if filters:
        items_stmt = items_stmt.where(*filters)

    rows = db.execute(items_stmt).all()
    items = [(row[0], int(row[1])) for row in rows]
    return items, total


def _create_or_attach_member_no_commit(
    db: Session,
    *,
    organization: Organization,
    full_name: str,
    email: str,
    password: str | None,
    role: OrganizationRole,
    must_change_password: bool,
    invited_by: uuid.UUID | None,
) -> OrganizationMembership:
    normalized_email = normalize_email(email)
    user = get_user_by_email(db, normalized_email)
    if user is None:
        if not password:
            raise PasswordRequiredError(
                "Password is required when creating a new user account."
            )
        user = User(
            full_name=full_name.strip(),
            email=normalized_email,
            password_hash=hash_password(password),
            platform_role=PlatformRole.NONE,
            is_active=True,
            is_verified=False,
            must_change_password=must_change_password,
        )
        db.add(user)
        db.flush()
    else:
        existing_membership = db.scalar(
            select(OrganizationMembership).where(
                OrganizationMembership.organization_id == organization.id,
                OrganizationMembership.user_id == user.id,
            )
        )
        if existing_membership is not None:
            raise MembershipAlreadyExistsError(
                "This user is already a member of the organization."
            )

    membership = OrganizationMembership(
        organization_id=organization.id,
        user_id=user.id,
        role=role,
        invited_by=invited_by,
        is_active=True,
    )
    db.add(membership)
    db.flush()
    membership.user = user
    return membership


def create_organization(
    db: Session,
    *,
    name: str,
    slug: str | None = None,
    description: str | None = None,
    contact_email: str | None = None,
    domain: str | None = None,
    created_by_id: uuid.UUID | None = None,
    initial_owner: dict[str, object] | None = None,
    commit: bool = True,
) -> tuple[Organization, int]:
    """Create an ACTIVE organization. With commit=False the caller owns the transaction."""
    from app.services.organization_settings import build_default_organization_settings

    resolved_slug = _resolve_slug(name, slug)
    if get_organization_by_slug(db, resolved_slug) is not None:
        raise OrganizationSlugAlreadyExistsError(
            f"An organization with slug '{resolved_slug}' already exists."
        )

    organization = Organization(
        name=name.strip(),
        slug=resolved_slug,
        description=description,
        contact_email=normalize_email(contact_email) if contact_email else None,
        domain=normalize_domain(domain) if domain else None,
        status=OrganizationStatus.ACTIVE,
        status_reason=None,
        created_by_id=created_by_id,
    )
    db.add(organization)

    try:
        db.flush()
        organization.settings = build_default_organization_settings(organization)
        member_count = 0
        if initial_owner is not None:
            raw_password = initial_owner.get("password")
            _create_or_attach_member_no_commit(
                db,
                organization=organization,
                full_name=str(initial_owner["full_name"]),
                email=str(initial_owner["email"]),
                password=str(raw_password) if raw_password is not None else None,
                role=OrganizationRole.OWNER,
                must_change_password=bool(
                    initial_owner.get("must_change_password", True)
                ),
                invited_by=created_by_id,
            )
            member_count = 1
        if not commit:
            db.flush()
            return organization, member_count
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise OrganizationSlugAlreadyExistsError(
            "Could not create organization because a conflicting record exists."
        ) from exc
    except Exception:
        db.rollback()
        raise

    db.refresh(organization)
    return organization, member_count


def update_organization(
    db: Session,
    *,
    organization_id: uuid.UUID,
    updates: dict[str, object],
) -> tuple[Organization, int]:
    """Update organization metadata without altering its lifecycle status."""
    organization = get_organization_by_id(db, organization_id)
    if organization is None:
        raise OrganizationNotFoundError("Organization not found.")

    if "name" in updates and updates["name"] is not None:
        organization.name = str(updates["name"]).strip()

    if "slug" in updates and updates["slug"] is not None:
        resolved_slug = _resolve_slug(organization.name, str(updates["slug"]))
        if resolved_slug != organization.slug:
            existing = get_organization_by_slug(db, resolved_slug)
            if existing is not None and existing.id != organization.id:
                raise OrganizationSlugAlreadyExistsError(
                    f"An organization with slug '{resolved_slug}' already exists."
                )
            organization.slug = resolved_slug

    if "description" in updates:
        raw_desc = updates["description"]
        organization.description = str(raw_desc) if raw_desc is not None else None

    if "contact_email" in updates:
        raw_email = updates["contact_email"]
        organization.contact_email = (
            normalize_email(str(raw_email)) if raw_email is not None else None
        )

    if "domain" in updates:
        raw_domain = updates["domain"]
        organization.domain = (
            normalize_domain(str(raw_domain)) if raw_domain is not None else None
        )

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise OrganizationSlugAlreadyExistsError(
            "An organization with that slug already exists."
        ) from exc

    db.refresh(organization)
    return organization, get_organization_member_count(db, organization.id)


def update_organization_status(
    db: Session,
    *,
    organization_id: uuid.UUID,
    status: OrganizationStatus,
    reason: str | None = None,
) -> tuple[Organization, int]:
    """Activate or suspend an organization (SUPER_ADMIN only)."""
    organization = get_organization_by_id(db, organization_id)
    if organization is None:
        raise OrganizationNotFoundError("Organization not found.")

    organization.status = status
    if status == OrganizationStatus.ACTIVE and reason is None:
        organization.status_reason = None
    else:
        organization.status_reason = reason

    db.commit()
    db.refresh(organization)
    return organization, get_organization_member_count(db, organization.id)


def _has_department_memberships():
    return select(DepartmentMembership.user_id).where(
        DepartmentMembership.organization_id == OrganizationMembership.organization_id,
        DepartmentMembership.user_id == OrganizationMembership.user_id,
    ).exists()


def list_organization_members(
    db: Session,
    *,
    organization_id: uuid.UUID,
    role: OrganizationRole | None = None,
    is_active: bool | None = None,
    search: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[OrganizationMembership], int]:
    """List memberships for an organization with optional filters and pagination."""
    if get_organization_by_id(db, organization_id) is None:
        raise OrganizationNotFoundError("Organization not found.")

    filters = [OrganizationMembership.organization_id == organization_id]
    if role is not None:
        filters.append(OrganizationMembership.role == role)
    if is_active is not None:
        filters.append(OrganizationMembership.is_active == is_active)

    base_stmt = (
        select(OrganizationMembership)
        .join(User, OrganizationMembership.user_id == User.id)
        .where(*filters)
    )
    if search and search.strip():
        pattern = f"%{_escape_like(search.strip().lower())}%"
        base_stmt = base_stmt.where(
            or_(
                func.lower(User.full_name).like(pattern, escape="\\"),
                User.email.like(pattern, escape="\\"),
            )
        )

    total = int(
        db.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
    )

    items_stmt = (
        base_stmt.options(
            joinedload(OrganizationMembership.user),
            with_expression(OrganizationMembership.has_department_memberships, _has_department_memberships()),
        )
        .order_by(OrganizationMembership.joined_at.desc())
        .limit(limit)
        .offset(offset)
    )
    memberships = list(db.scalars(items_stmt).unique().all())
    return memberships, total


def add_organization_member(
    db: Session,
    *,
    organization_id: uuid.UUID,
    full_name: str,
    email: str,
    password: str | None,
    role: OrganizationRole,
    must_change_password: bool = True,
    invited_by: uuid.UUID | None = None,
    actor_org_role: OrganizationRole | None = None,
) -> OrganizationMembership:
    """Create a new unified user or attach an existing user to an organization."""
    check_management_role(actor_org_role)
    if actor_org_role == OrganizationRole.MANAGER and role == OrganizationRole.OWNER:
        raise OrganizationRoleForbiddenError(
            "Only an organization OWNER can assign the OWNER role."
        )

    organization = get_organization_by_id(db, organization_id)
    if organization is None:
        raise OrganizationNotFoundError("Organization not found.")

    try:
        membership = _create_or_attach_member_no_commit(
            db,
            organization=organization,
            full_name=full_name,
            email=email,
            password=password,
            role=role,
            must_change_password=must_change_password,
            invited_by=invited_by,
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise MembershipAlreadyExistsError(
            "This user is already a member of the organization."
        ) from exc
    except Exception:
        db.rollback()
        raise

    loaded = db.scalar(
        select(OrganizationMembership)
        .options(joinedload(OrganizationMembership.user))
        .where(OrganizationMembership.id == membership.id)
    )
    assert loaded is not None
    return loaded


def update_organization_member(
    db: Session,
    *,
    organization_id: uuid.UUID,
    membership_id: uuid.UUID,
    role: OrganizationRole | None = None,
    is_active: bool | None = None,
    actor_user_id: uuid.UUID | None = None,
    actor_org_role: OrganizationRole | None = None,
) -> OrganizationMembership:
    """Update a membership's role or active status within the organization."""
    check_management_role(actor_org_role)
    membership = db.scalar(
        select(OrganizationMembership)
        .with_for_update(of=OrganizationMembership)
        .options(joinedload(OrganizationMembership.user))
        .where(
            OrganizationMembership.id == membership_id,
            OrganizationMembership.organization_id == organization_id,
        )
    )
    if membership is None:
        raise MembershipNotFoundError("Organization membership not found.")

    if actor_user_id is not None and membership.user_id == actor_user_id:
        if is_active is False:
            raise SelfModificationForbiddenError(
                "You cannot deactivate your own membership."
            )
        if role is not None and role != membership.role:
            raise SelfModificationForbiddenError(
                "You cannot change your own organization role."
            )

    if actor_org_role == OrganizationRole.MANAGER:
        if membership.role == OrganizationRole.OWNER:
            raise OrganizationRoleForbiddenError(
                "Only an organization OWNER can modify an OWNER membership."
            )
        if role == OrganizationRole.OWNER:
            raise OrganizationRoleForbiddenError(
                "Only an organization OWNER can assign the OWNER role."
            )

    if membership.managed_department_id is not None and (
        is_active is False or (role is not None and role != OrganizationRole.MANAGER)
    ):
        if actor_org_role == OrganizationRole.MANAGER:
            raise OrganizationRoleForbiddenError("Only an Owner can unassign a department Manager.")
        membership.managed_department_id = None

    if role is not None:
        membership.role = role
    if is_active is not None:
        membership.is_active = is_active

    db.commit()
    db.refresh(membership)
    return membership


def remove_organization_member(
    db: Session,
    *,
    organization_id: uuid.UUID,
    membership_id: uuid.UUID,
    actor_user_id: uuid.UUID | None = None,
    actor_org_role: OrganizationRole | None = None,
) -> None:
    """Remove a user's membership from an organization without deleting their unified user record."""
    check_management_role(actor_org_role)
    membership = db.scalar(
        select(OrganizationMembership).with_for_update().where(
            OrganizationMembership.id == membership_id,
            OrganizationMembership.organization_id == organization_id,
        )
    )
    if membership is None:
        raise MembershipNotFoundError("Organization membership not found.")

    if actor_user_id is not None and membership.user_id == actor_user_id:
        raise SelfModificationForbiddenError(
            "You cannot remove your own membership."
        )

    if (
        actor_org_role == OrganizationRole.MANAGER
        and membership.role == OrganizationRole.OWNER
    ):
        raise OrganizationRoleForbiddenError(
            "Only an organization OWNER can remove an OWNER membership."
        )

    if actor_org_role == OrganizationRole.MANAGER:
        if membership.role == OrganizationRole.MANAGER:
            raise OrganizationRoleForbiddenError("Only an Owner can remove a Manager.")
        # Deleting the parent would cascade to every department, including other teams.
        if db.scalar(select(_has_department_memberships()).where(OrganizationMembership.id == membership.id)):
            raise OrganizationRoleForbiddenError(
                "Remove the employee from your department instead of the organization."
            )
    db.delete(membership)
    db.commit()


def authenticate_organization_user(
    db: Session,
    *,
    email: str,
    password: str,
    organization_slug: str | None = None,
) -> tuple[User, Organization, OrganizationMembership] | None:
    """Authenticate a unified user and resolve their active organization context."""
    user = authenticate_user(db, email=email, password=password)
    if user is None:
        return None
    if not user.is_active:
        raise OrganizationAccountInactiveError("Account is deactivated.")

    if organization_slug is not None:
        org = get_organization_by_slug(db, organization_slug)
        if org is None:
            return None
        membership = db.scalar(
            select(OrganizationMembership)
            .options(joinedload(OrganizationMembership.user))
            .where(
                OrganizationMembership.organization_id == org.id,
                OrganizationMembership.user_id == user.id,
            )
        )
        if membership is None:
            return None
        if not membership.is_active:
            raise OrganizationAccountInactiveError(
                "Organization membership is deactivated."
            )
        if org.status != OrganizationStatus.ACTIVE:
            raise OrganizationSuspendedError("Organization is suspended.")
        return user, org, membership

    memberships = list(
        db.scalars(
            select(OrganizationMembership)
            .options(
                joinedload(OrganizationMembership.organization),
                joinedload(OrganizationMembership.user),
            )
            .where(
                OrganizationMembership.user_id == user.id,
                OrganizationMembership.is_active.is_(True),
            )
        )
        .unique()
        .all()
    )
    if not memberships:
        raise OrganizationAccountInactiveError(
            "No active organization membership found for this account."
        )

    active_org_memberships = [
        m for m in memberships if m.organization.status == OrganizationStatus.ACTIVE
    ]
    if not active_org_memberships:
        raise OrganizationSuspendedError("Organization is suspended.")
    if len(active_org_memberships) > 1:
        raise OrganizationSelectionRequiredError(
            "Multiple active organizations found; please specify organization_slug."
        )

    selected = active_org_memberships[0]
    return user, selected.organization, selected
