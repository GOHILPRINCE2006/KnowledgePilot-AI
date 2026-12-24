import re
import uuid
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    AnyHttpUrl,
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    ValidationError,
    field_validator,
    model_validator,
)

from app.models.organization_settings import (
    MAX_PASSWORD_MIN_LENGTH,
    MAX_SESSION_TIMEOUT_MINUTES,
    MIN_PASSWORD_MIN_LENGTH,
    MIN_SESSION_TIMEOUT_MINUTES,
)

_HTTP_URL_ADAPTER = TypeAdapter(AnyHttpUrl)
_COUNTRY_RE = re.compile(r"^[A-Za-z]{2}$")
_PHONE_RE = re.compile(r"^\+?[0-9][0-9\s\-().]{5,30}$")
_LANGUAGE_RE = re.compile(r"^[a-z]{2,3}(?:-[a-z0-9]{2,8})*$")

_NON_NULLABLE_UPDATE_FIELDS = frozenset(
    {
        "timezone",
        "default_language",
        "is_active",
        "allow_member_invites",
        "allow_public_signup",
        "session_timeout_minutes",
        "password_min_length",
        "require_special_character",
        "require_number",
        "require_uppercase",
        "extra_settings",
    }
)


def _validate_optional_http_url(value: str | None, *, field_name: str) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    if not stripped:
        return None
    if len(stripped) > 500:
        raise ValueError(f"{field_name} must not exceed 500 characters.")
    try:
        validated = _HTTP_URL_ADAPTER.validate_python(stripped)
    except ValidationError as exc:
        raise ValueError(f"{field_name} must be a valid http or https URL.") from exc
    return str(validated)


def _validate_optional_text(
    value: str | None, *, max_length: int, field_name: str
) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    if not stripped:
        return None
    if len(stripped) > max_length:
        raise ValueError(f"{field_name} must not exceed {max_length} characters.")
    return stripped


class OrganizationSettingsRead(BaseModel):
    """Public representation of an organization's profile and policy settings."""

    model_config = ConfigDict(from_attributes=True)

    organization_id: uuid.UUID

    # Organization profile & branding
    display_name: str | None
    logo_url: str | None
    website: str | None
    timezone: str
    country: str | None
    address: str | None
    phone: str | None
    default_language: str
    is_active: bool

    # Platform / security policies
    allow_member_invites: bool
    allow_public_signup: bool
    session_timeout_minutes: int
    password_min_length: int
    require_special_character: bool
    require_number: bool
    require_uppercase: bool

    # Extensible settings container
    extra_settings: dict[str, Any]

    created_at: datetime
    updated_at: datetime


class OrganizationSettingsUpdateRequest(BaseModel):
    """Partial update payload for organization profile and policy settings."""

    model_config = ConfigDict(extra="forbid")

    # Organization profile & branding
    display_name: str | None = Field(default=None, max_length=150)
    logo_url: str | None = Field(default=None, max_length=500)
    website: str | None = Field(default=None, max_length=500)
    timezone: str | None = Field(default=None, max_length=64)
    country: str | None = Field(default=None, max_length=2)
    address: str | None = Field(default=None, max_length=1000)
    phone: str | None = Field(default=None, max_length=32)
    default_language: str | None = Field(default=None, max_length=10)
    is_active: bool | None = None

    # Platform / security policies
    allow_member_invites: bool | None = None
    allow_public_signup: bool | None = None
    session_timeout_minutes: int | None = Field(
        default=None,
        ge=MIN_SESSION_TIMEOUT_MINUTES,
        le=MAX_SESSION_TIMEOUT_MINUTES,
    )
    password_min_length: int | None = Field(
        default=None,
        ge=MIN_PASSWORD_MIN_LENGTH,
        le=MAX_PASSWORD_MIN_LENGTH,
    )
    require_special_character: bool | None = None
    require_number: bool | None = None
    require_uppercase: bool | None = None

    # Extensible settings container
    extra_settings: dict[str, Any] | None = None

    @model_validator(mode="after")
    def reject_explicit_null_for_required_fields(
        self,
    ) -> "OrganizationSettingsUpdateRequest":
        for field_name in _NON_NULLABLE_UPDATE_FIELDS:
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null.")
        return self

    @field_validator("display_name")
    @classmethod
    def validate_display_name(cls, value: str | None) -> str | None:
        return _validate_optional_text(
            value, max_length=150, field_name="Display name"
        )

    @field_validator("logo_url")
    @classmethod
    def validate_logo_url(cls, value: str | None) -> str | None:
        return _validate_optional_http_url(value, field_name="Logo URL")

    @field_validator("website")
    @classmethod
    def validate_website(cls, value: str | None) -> str | None:
        return _validate_optional_http_url(value, field_name="Website")

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError("Timezone cannot be empty.")
        try:
            tz = ZoneInfo(stripped)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"Invalid IANA timezone: {stripped}") from exc
        return tz.key

    @field_validator("country")
    @classmethod
    def validate_country(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            return None
        if not _COUNTRY_RE.match(stripped):
            raise ValueError("Country must be a 2-letter ISO alpha-2 code (e.g. US, IN).")
        return stripped.upper()

    @field_validator("address")
    @classmethod
    def validate_address(cls, value: str | None) -> str | None:
        return _validate_optional_text(value, max_length=1000, field_name="Address")

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            return None
        if not _PHONE_RE.match(stripped):
            raise ValueError(
                "Phone number must contain only digits, spaces, hyphens, parentheses, and an optional leading +."
            )
        digit_count = sum(1 for ch in stripped if ch.isdigit())
        if digit_count < 7 or digit_count > 15:
            raise ValueError("Phone number must contain between 7 and 15 digits.")
        return stripped

    @field_validator("default_language")
    @classmethod
    def validate_default_language(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip().lower()
        if not normalized or not _LANGUAGE_RE.match(normalized):
            raise ValueError(
                "Default language must be a valid language tag (e.g. en, en-us, hi)."
            )
        return normalized
