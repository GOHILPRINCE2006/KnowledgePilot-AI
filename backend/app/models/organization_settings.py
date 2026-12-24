import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

import sqlalchemy as sa
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.organization import Organization

DEFAULT_TIMEZONE = "UTC"
DEFAULT_LANGUAGE = "en"
DEFAULT_SESSION_TIMEOUT_MINUTES = 60
DEFAULT_PASSWORD_MIN_LENGTH = 8
MIN_SESSION_TIMEOUT_MINUTES = 5
MAX_SESSION_TIMEOUT_MINUTES = 10080
MIN_PASSWORD_MIN_LENGTH = 8
MAX_PASSWORD_MIN_LENGTH = 128


class OrganizationSettings(Base):
    """One-to-one profile, branding, and policy settings for an organization."""

    __tablename__ = "organization_settings"
    __table_args__ = (
        CheckConstraint(
            "country IS NULL OR (char_length(country) = 2 AND country = upper(country))",
            name="ck_organization_settings_country_iso2",
        ),
        CheckConstraint(
            f"session_timeout_minutes >= {MIN_SESSION_TIMEOUT_MINUTES} "
            f"AND session_timeout_minutes <= {MAX_SESSION_TIMEOUT_MINUTES}",
            name="ck_organization_settings_session_timeout_range",
        ),
        CheckConstraint(
            f"password_min_length >= {MIN_PASSWORD_MIN_LENGTH} "
            f"AND password_min_length <= {MAX_PASSWORD_MIN_LENGTH}",
            name="ck_organization_settings_password_min_length_range",
        ),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        primary_key=True,
    )

    # Organization profile & branding
    display_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    logo_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    website: Mapped[str | None] = mapped_column(String(500), nullable=True)
    timezone: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default=DEFAULT_TIMEZONE,
        server_default=DEFAULT_TIMEZONE,
    )
    country: Mapped[str | None] = mapped_column(
        String(2),
        nullable=True,
        index=True,
    )
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    default_language: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        default=DEFAULT_LANGUAGE,
        server_default=DEFAULT_LANGUAGE,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=sa.true(),
        index=True,
    )

    # Platform / security policies (per organization)
    allow_member_invites: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=sa.true(),
    )
    allow_public_signup: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=sa.false(),
    )
    session_timeout_minutes: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=DEFAULT_SESSION_TIMEOUT_MINUTES,
        server_default=sa.text(str(DEFAULT_SESSION_TIMEOUT_MINUTES)),
    )
    password_min_length: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=DEFAULT_PASSWORD_MIN_LENGTH,
        server_default=sa.text(str(DEFAULT_PASSWORD_MIN_LENGTH)),
    )
    require_special_character: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=sa.true(),
    )
    require_number: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=sa.true(),
    )
    require_uppercase: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=sa.true(),
    )

    # Extensible bag for future non-indexed settings without schema changes
    extra_settings: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=sa.text("'{}'::jsonb"),
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        server_default=sa.func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        server_default=sa.func.now(),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    organization: Mapped["Organization"] = relationship(back_populates="settings")

    @validates("display_name", "logo_url", "website", "address", "phone")
    def _validate_optional_text(self, _key: str, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @validates("country")
    def _validate_country(self, _key: str, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip().upper()
        return normalized or None

    @validates("default_language")
    def _validate_default_language(self, _key: str, value: str) -> str:
        return value.strip().lower()

    @validates("timezone")
    def _validate_timezone(self, _key: str, value: str) -> str:
        return value.strip()
