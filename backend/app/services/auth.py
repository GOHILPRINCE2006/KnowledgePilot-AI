from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import dummy_verify_password, verify_password
from app.models.user import User, normalize_email


def get_user_by_email(db: Session, email: str) -> User | None:
    """Look up a unified user record by normalized email."""
    normalized = normalize_email(email)
    stmt = select(User).where(User.email == normalized)
    return db.scalar(stmt)


def authenticate_user(
    db: Session, *, email: str, password: str
) -> User | None:
    """Verify email and password against the unified users table."""
    user = get_user_by_email(db, email)
    if user is None:
        dummy_verify_password(password)
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user
