"""One account password and one revocation counter across all sign-in contexts."""

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.security import hash_password, verify_password
from app.models.organization import Organization, OrganizationMembership, OrganizationStatus
from app.models.organization_settings import OrganizationSettings
from app.models.user import User
from app.schemas.user import PasswordChangeRequest
from app.services.invitation import PasswordPolicyError, validate_new_user_password_policy


class PasswordChangeRejected(Exception):
    """The current credential or the authenticated session is no longer valid."""


def effective_policy(db: Session, user: User) -> OrganizationSettings:
    """Combine active workspace policies without revealing which workspaces apply."""
    policies = db.scalars(
        select(OrganizationSettings)
        .select_from(OrganizationMembership)
        .join(Organization, Organization.id == OrganizationMembership.organization_id)
        .outerjoin(OrganizationSettings, OrganizationSettings.organization_id == Organization.id)
        .where(
            OrganizationMembership.user_id == user.id,
            OrganizationMembership.is_active.is_(True),
            Organization.status == OrganizationStatus.ACTIVE,
        )
    ).all()
    # A missing settings row means the default workspace rules, not a policy exemption.
    return OrganizationSettings(
        password_min_length=max([15] + [p.password_min_length for p in policies if p]),
        require_uppercase=any(p is None or p.require_uppercase for p in policies),
        require_number=any(p is None or p.require_number for p in policies),
        require_special_character=any(p is None or p.require_special_character for p in policies),
    )


def change_password(db: Session, user: User, payload: PasswordChangeRequest) -> None:
    current = payload.current_password.get_secret_value()
    new = payload.new_password.get_secret_value()
    if new != payload.confirm_new_password.get_secret_value() or new == current:
        raise PasswordPolicyError()
    if len(set(new)) < 2 or "\r" in new or "\n" in new:
        raise PasswordPolicyError()
    validate_new_user_password_policy(new, effective_policy(db, user))
    if not verify_password(current, user.password_hash):
        raise PasswordChangeRejected()

    # Compare-and-swap: two concurrent requests verified against the same old
    # password cannot both succeed. Revoke every JWT in the same transaction.
    changed = db.scalar(
        update(User)
        .where(
            User.id == user.id,
            User.is_active.is_(True),
            User.session_version == user.session_version,
        )
        .values(
            password_hash=hash_password(new),
            must_change_password=False,
            session_version=User.session_version + 1,
        )
        .returning(User.id)
    )
    if changed is None:
        db.rollback()
        raise PasswordChangeRejected()
    db.commit()
