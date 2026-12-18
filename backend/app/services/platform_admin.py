import uuid

from email_validator import EmailNotValidError, validate_email
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import (
    dummy_verify_password,
    hash_password,
    verify_password,
)
from app.models.platform_user import PlatformRole, PlatformUser, normalize_email


class SuperAdminAlreadyExistsError(Exception):
    """Raised when an initial Super Admin account already exists."""


class EmailAlreadyExistsError(Exception):
    """Raised when an account with the given email already exists."""


class PlatformUserNotFoundError(Exception):
    """Raised when a platform user cannot be found."""


class RoleOperationForbiddenError(Exception):
    """Raised when an operation is disallowed for the target platform role."""


def get_platform_user_by_email(db: Session, email: str) -> PlatformUser | None:
    """Look up a platform user by normalized email."""
    normalized = normalize_email(email)
    stmt = select(PlatformUser).where(PlatformUser.email == normalized)
    return db.scalar(stmt)


def authenticate_platform_user(
    db: Session, *, email: str, password: str
) -> PlatformUser | None:
    """Verify email and password, returning the user when credentials match."""
    user = get_platform_user_by_email(db, email)
    if user is None:
        dummy_verify_password(password)
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user


def list_platform_users(db: Session) -> list[PlatformUser]:
    """Return all platform users ordered by creation timestamp descending."""
    stmt = select(PlatformUser).order_by(PlatformUser.created_at.desc())
    return list(db.scalars(stmt).all())


def bootstrap_super_admin(
    db: Session, *, email: str, full_name: str, password: str
) -> PlatformUser:
    """Provision the initial SUPER_ADMIN account once in a controlled bootstrap flow."""
    existing_super_admin = db.scalar(
        select(PlatformUser).where(
            PlatformUser.platform_role == PlatformRole.SUPER_ADMIN
        )
    )
    if existing_super_admin is not None:
        raise SuperAdminAlreadyExistsError(
            "Initial Super Admin already exists. Refusing to create another."
        )

    cleaned_name = full_name.strip()
    if len(cleaned_name) < 2:
        raise ValueError("Full name must be at least 2 characters long.")

    try:
        validated_email = validate_email(
            normalize_email(email), check_deliverability=False
        ).normalized
    except EmailNotValidError as exc:
        raise ValueError(f"Invalid email address: {exc}") from exc

    normalized = normalize_email(validated_email)
    if get_platform_user_by_email(db, normalized) is not None:
        raise EmailAlreadyExistsError(
            "An account with this email already exists and cannot be promoted."
        )

    user = PlatformUser(
        full_name=cleaned_name,
        email=normalized,
        password_hash=hash_password(password),
        platform_role=PlatformRole.SUPER_ADMIN,
        is_active=True,
        is_verified=True,
        must_change_password=False,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise EmailAlreadyExistsError(
            "Could not create Super Admin because a conflicting account already exists."
        ) from exc
    db.refresh(user)
    return user


def create_admin_account(
    db: Session,
    *,
    full_name: str,
    email: str,
    password: str,
    must_change_password: bool = True,
) -> PlatformUser:
    """Create a restricted ADMIN account (role is fixed to PlatformRole.ADMIN)."""
    normalized = normalize_email(email)
    if get_platform_user_by_email(db, normalized) is not None:
        raise EmailAlreadyExistsError("An account with this email already exists.")

    user = PlatformUser(
        full_name=full_name.strip(),
        email=normalized,
        password_hash=hash_password(password),
        platform_role=PlatformRole.ADMIN,
        is_active=True,
        is_verified=False,
        must_change_password=must_change_password,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise EmailAlreadyExistsError(
            "An account with this email already exists."
        ) from exc
    db.refresh(user)
    return user


def update_admin_status(
    db: Session, *, admin_id: uuid.UUID, is_active: bool
) -> PlatformUser:
    """Activate or deactivate an ADMIN account (never modifies SUPER_ADMIN accounts)."""
    user = db.get(PlatformUser, admin_id)
    if user is None:
        raise PlatformUserNotFoundError("Platform user not found.")
    if user.platform_role != PlatformRole.ADMIN:
        raise RoleOperationForbiddenError(
            "Only ADMIN accounts can be activated or deactivated via this operation."
        )
    user.is_active = is_active
    db.commit()
    db.refresh(user)
    return user
