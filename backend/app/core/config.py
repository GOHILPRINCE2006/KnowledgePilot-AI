import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Literal, cast

from dotenv import load_dotenv
from sqlalchemy.engine import make_url

BACKEND_DIR = Path(__file__).resolve().parents[2]
ENV_FILE = BACKEND_DIR / ".env"
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
_VALID_SAMESITE = {"lax", "strict", "none"}

SameSiteMode = Literal["lax", "strict", "none"]


def normalize_database_url(raw_url: str) -> str:
    """Normalize PostgreSQL URLs to use psycopg and require SSL for remote hosts."""
    cleaned = raw_url.strip()
    if not cleaned:
        return ""

    url = make_url(cleaned)
    if url.drivername in {"postgres", "postgresql"}:
        url = url.set(drivername="postgresql+psycopg")

    if (
        url.host
        and url.host.lower() not in _LOCAL_HOSTS
        and "sslmode" not in url.query
    ):
        url = url.update_query_dict({"sslmode": "require"})

    return url.render_as_string(hide_password=False)


def _parse_bool(raw_value: str | None, default: bool) -> bool:
    if raw_value is None or not raw_value.strip():
        return default
    return raw_value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_int(raw_value: str | None, default: int) -> int:
    if raw_value is None or not raw_value.strip():
        return default
    value = int(raw_value.strip())
    if value <= 0:
        raise ValueError("Integer configuration values must be positive.")
    return value


def _parse_samesite(raw_value: str | None, default: SameSiteMode = "lax") -> SameSiteMode:
    if raw_value is None or not raw_value.strip():
        return default
    normalized = raw_value.strip().lower()
    if normalized not in _VALID_SAMESITE:
        raise ValueError("AUTH_COOKIE_SAMESITE must be one of: lax, strict, none.")
    return cast(SameSiteMode, normalized)


@dataclass(frozen=True)
class Settings:
    """Application settings loaded from environment variables."""

    database_url: str = field(repr=False)
    jwt_secret_key: str = field(repr=False)
    jwt_algorithm: str
    jwt_expire_minutes: int
    environment: str
    auth_cookie_name: str
    org_auth_cookie_name: str
    auth_cookie_secure: bool
    auth_cookie_samesite: SameSiteMode
    frontend_base_url: str
    invitation_expire_hours: int
    email_provider: str
    smtp_host: str
    smtp_port: int
    smtp_username: str
    smtp_password: str = field(repr=False)
    smtp_from_email: str
    smtp_from_name: str
    smtp_use_tls: bool
    smtp_use_ssl: bool


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    load_dotenv(ENV_FILE)
    environment = os.getenv("ENVIRONMENT", "development").strip().lower() or "development"
    default_secure = environment == "production"

    return Settings(
        database_url=normalize_database_url(os.getenv("DATABASE_URL", "")),
        jwt_secret_key=os.getenv("JWT_SECRET_KEY", "").strip(),
        jwt_algorithm="HS256",
        jwt_expire_minutes=_parse_int(os.getenv("JWT_EXPIRE_MINUTES"), default=60),
        environment=environment,
        auth_cookie_name=os.getenv("AUTH_COOKIE_NAME", "kp_access_token").strip()
        or "kp_access_token",
        org_auth_cookie_name=os.getenv(
            "ORG_AUTH_COOKIE_NAME", "kp_org_access_token"
        ).strip()
        or "kp_org_access_token",
        auth_cookie_secure=_parse_bool(
            os.getenv("AUTH_COOKIE_SECURE"), default=default_secure
        ),
        auth_cookie_samesite=_parse_samesite(
            os.getenv("AUTH_COOKIE_SAMESITE"), default="lax"
        ),
        frontend_base_url=(
            os.getenv("FRONTEND_BASE_URL", "http://localhost:5173").strip().rstrip("/")
            or "http://localhost:5173"
        ),
        invitation_expire_hours=_parse_int(
            os.getenv("INVITATION_EXPIRE_HOURS"), default=72
        ),
        email_provider=(
            os.getenv("EMAIL_PROVIDER", "smtp").strip().lower() or "smtp"
        ),
        smtp_host=os.getenv("SMTP_HOST", "").strip(),
        smtp_port=_parse_int(os.getenv("SMTP_PORT"), default=587),
        smtp_username=os.getenv("SMTP_USERNAME", "").strip(),
        smtp_password=os.getenv("SMTP_PASSWORD", ""),
        smtp_from_email=(
            os.getenv("SMTP_FROM_EMAIL", "noreply@knowledgepilot.ai").strip()
            or "noreply@knowledgepilot.ai"
        ),
        smtp_from_name=(
            os.getenv("SMTP_FROM_NAME", "KnowledgePilot AI").strip()
            or "KnowledgePilot AI"
        ),
        smtp_use_tls=_parse_bool(os.getenv("SMTP_USE_TLS"), default=True),
        smtp_use_ssl=_parse_bool(os.getenv("SMTP_USE_SSL"), default=False),
    )
