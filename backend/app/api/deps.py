import uuid
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request, status
from jwt import InvalidTokenError
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.core.security import decode_access_token, decode_org_access_token
from app.db.session import get_db
from app.models.organization import (
    Organization,
    OrganizationMembership,
    OrganizationRole,
    OrganizationStatus,
)
from app.models.user import PlatformRole, User


@dataclass(frozen=True)
class OrgContext:
    """Verified organization-scoped authentication context."""

    user: User
    organization: Organization
    membership: OrganizationMembership


def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
) -> User:
    """Resolve the currently authenticated platform user from the HTTP-only cookie."""
    settings = get_settings()
    token = request.cookies.get(settings.auth_cookie_name)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )

    try:
        payload = decode_access_token(token)
        user_id = uuid.UUID(str(payload["sub"]))
        token_role = str(payload["role"])
    except (InvalidTokenError, ValueError, KeyError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        ) from exc

    user = db.get(User, user_id)
    if user is None or user.platform_role.value != token_role:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )
    return user


def get_current_active_user(
    current_user: User = Depends(get_current_user),
) -> User:
    """Ensure the authenticated user account is active."""
    if not current_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated",
        )
    return current_user


def require_platform_admin(
    current_user: User = Depends(get_current_active_user),
) -> User:
    """Allow access to active SUPER_ADMIN or ADMIN users only (rejects NONE)."""
    if current_user.platform_role not in {
        PlatformRole.SUPER_ADMIN,
        PlatformRole.ADMIN,
    }:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Platform administrator privileges required",
        )
    return current_user


def require_super_admin(
    current_user: User = Depends(get_current_active_user),
) -> User:
    """Restrict access strictly to active SUPER_ADMIN users."""
    if current_user.platform_role != PlatformRole.SUPER_ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Super Admin privileges required",
        )
    return current_user


def get_current_org_context(
    request: Request,
    db: Session = Depends(get_db),
) -> OrgContext:
    """Resolve the active user and organization membership from the org HTTP-only cookie."""
    settings = get_settings()
    token = request.cookies.get(settings.org_auth_cookie_name)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )

    try:
        payload = decode_org_access_token(token)
        user_id = uuid.UUID(str(payload["sub"]))
        organization_id = uuid.UUID(str(payload["org_id"]))
        token_role = str(payload["role"])
    except (InvalidTokenError, ValueError, KeyError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        ) from exc

    membership = db.scalar(
        select(OrganizationMembership)
        .options(
            joinedload(OrganizationMembership.user),
            joinedload(OrganizationMembership.organization),
        )
        .where(
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.organization_id == organization_id,
        )
    )
    if membership is None or membership.role.value != token_role:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )
    if not membership.user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated",
        )
    if not membership.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Organization membership is deactivated",
        )
    if membership.organization.status != OrganizationStatus.ACTIVE:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Organization is suspended",
        )
    return OrgContext(
        user=membership.user,
        organization=membership.organization,
        membership=membership,
    )


def require_org_owner(
    org_context: OrgContext = Depends(get_current_org_context),
) -> OrgContext:
    """Restrict access strictly to active OWNER members of an active organization."""
    if org_context.membership.role != OrganizationRole.OWNER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Organization owner privileges required",
        )
    return org_context


def require_org_admin(
    org_context: OrgContext = Depends(get_current_org_context),
) -> OrgContext:
    """Allow access to active OWNER or ADMIN members of an active organization."""
    if org_context.membership.role not in {
        OrganizationRole.OWNER,
        OrganizationRole.ADMIN,
    }:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Organization administrator privileges required",
        )
    return org_context
