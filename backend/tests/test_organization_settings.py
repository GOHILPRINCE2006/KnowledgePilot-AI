import uuid
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.session import get_db, get_engine
from app.main import app
from app.models.organization import Organization, OrganizationStatus
from app.models.organization_settings import OrganizationSettings
from app.models.user import PlatformRole, User
from app.schemas.organization_settings import OrganizationSettingsUpdateRequest


@pytest.fixture()
def db_session() -> Generator[Session, None, None]:
    """Provide a real PostgreSQL session wrapped in a rolled-back transaction."""
    settings = get_settings()
    if not settings.database_url:
        pytest.skip("DATABASE_URL is not configured in backend/.env")

    engine = get_engine()
    connection = engine.connect()
    outer_tx = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        outer_tx.rollback()
        connection.close()


@pytest.fixture()
def client(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> Generator[TestClient, None, None]:
    """Provide a FastAPI TestClient wired to the transactional database session."""
    get_settings.cache_clear()
    monkeypatch.setenv(
        "JWT_SECRET_KEY",
        "test-only-super-secret-signing-key-with-at-least-32-chars",
    )
    monkeypatch.setenv("AUTH_COOKIE_SECURE", "false")

    def override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        get_settings.cache_clear()


def _create_user(
    db_session: Session,
    *,
    role: PlatformRole,
    email: str,
    password: str,
    full_name: str,
) -> User:
    user = User(
        full_name=full_name,
        email=email,
        password_hash=hash_password(password),
        platform_role=role,
        is_active=True,
        is_verified=True,
        must_change_password=False,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


def _platform_login(client: TestClient, email: str, password: str) -> None:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert resp.status_code == 200


def _org_login(
    client: TestClient, email: str, password: str, organization_slug: str
) -> None:
    resp = client.post(
        "/api/v1/org/auth/login",
        json={
            "email": email,
            "password": password,
            "organization_slug": organization_slug,
        },
    )
    assert resp.status_code == 200


def test_settings_schema_validation_accepts_and_normalizes_valid_payload() -> None:
    payload = OrganizationSettingsUpdateRequest.model_validate(
        {
            "display_name": "  Acme Enterprise  ",
            "logo_url": "https://cdn.example.com/logo.png",
            "website": "https://acme.example.com",
            "timezone": "Asia/Kolkata",
            "country": "in",
            "address": "  100 Main Street  ",
            "phone": "+91 (987) 654-3210",
            "default_language": "EN-US",
            "is_active": True,
            "allow_member_invites": False,
            "allow_public_signup": True,
            "session_timeout_minutes": 120,
            "password_min_length": 12,
            "require_special_character": True,
            "require_number": True,
            "require_uppercase": False,
            "extra_settings": {"branding_primary_color": "#0f172a"},
        }
    )

    assert payload.display_name == "Acme Enterprise"
    assert payload.logo_url == "https://cdn.example.com/logo.png"
    assert payload.website == "https://acme.example.com/"
    assert payload.timezone == "Asia/Kolkata"
    assert payload.country == "IN"
    assert payload.address == "100 Main Street"
    assert payload.phone == "+91 (987) 654-3210"
    assert payload.default_language == "en-us"
    assert payload.session_timeout_minutes == 120
    assert payload.password_min_length == 12
    assert payload.extra_settings == {"branding_primary_color": "#0f172a"}


@pytest.mark.parametrize(
    "bad_payload",
    [
        {"timezone": "Mars/Olympus"},
        {"timezone": "   "},
        {"timezone": None},
        {"logo_url": "javascript:alert(1)"},
        {"website": "ftp://acme.example.com"},
        {"website": "not-a-url"},
        {"country": "IND"},
        {"country": "1A"},
        {"phone": "abc-123"},
        {"phone": "12345"},
        {"phone": "1234567890123456"},
        {"default_language": "english_US"},
        {"default_language": None},
        {"session_timeout_minutes": 4},
        {"session_timeout_minutes": 10081},
        {"session_timeout_minutes": None},
        {"password_min_length": 7},
        {"password_min_length": 129},
        {"password_min_length": None},
        {"allow_member_invites": None},
        {"extra_settings": None},
        {"unknown_setting": True},
    ],
)
def test_settings_schema_validation_rejects_invalid_payloads(
    bad_payload: dict[str, object],
) -> None:
    with pytest.raises(ValidationError):
        OrganizationSettingsUpdateRequest.model_validate(bad_payload)


def test_settings_schema_allows_explicit_null_for_nullable_fields() -> None:
    payload = OrganizationSettingsUpdateRequest.model_validate(
        {
            "display_name": None,
            "logo_url": None,
            "website": None,
            "country": None,
            "address": None,
            "phone": None,
        }
    )
    dumped = payload.model_dump(exclude_unset=True)
    assert dumped == {
        "display_name": None,
        "logo_url": None,
        "website": None,
        "country": None,
        "address": None,
        "phone": None,
    }


def test_settings_endpoints_require_auth(client: TestClient) -> None:
    org_id = uuid.uuid4()

    assert (
        client.get(f"/api/v1/platform/organizations/{org_id}/settings").status_code
        == 401
    )
    assert (
        client.patch(
            f"/api/v1/platform/organizations/{org_id}/settings",
            json={"timezone": "UTC"},
        ).status_code
        == 401
    )
    assert client.get("/api/v1/org/settings").status_code == 401
    assert (
        client.patch("/api/v1/org/settings", json={"timezone": "UTC"}).status_code
        == 401
    )


def test_settings_defaults_lazy_create_permissions_and_tenant_isolation(
    client: TestClient, db_session: Session
) -> None:
    suffix = uuid.uuid4().hex[:8]
    super_email = f"sa-settings.{suffix}@example.com"
    admin_email = f"padmin-settings.{suffix}@example.com"
    platform_pw = "StrongPlatformPass!2026"

    _create_user(
        db_session,
        role=PlatformRole.SUPER_ADMIN,
        email=super_email,
        password=platform_pw,
        full_name="Root Super Admin",
    )
    _create_user(
        db_session,
        role=PlatformRole.ADMIN,
        email=admin_email,
        password=platform_pw,
        full_name="Platform Admin",
    )

    # Create two organizations via API; default settings must be provisioned automatically.
    _platform_login(client, admin_email, platform_pw)
    owner_a_email = f"owner-a.{suffix}@example.com"
    owner_a_pw = "OwnerAPassword!2026"
    org_a_resp = client.post(
        "/api/v1/platform/organizations",
        json={
            "name": f"Alpha Settings {suffix}",
            "initial_owner": {
                "full_name": "Alpha Owner",
                "email": owner_a_email,
                "password": owner_a_pw,
            },
        },
    )
    assert org_a_resp.status_code == 201
    org_a = org_a_resp.json()

    org_b_resp = client.post(
        "/api/v1/platform/organizations",
        json={"name": f"Beta Settings {suffix}"},
    )
    assert org_b_resp.status_code == 201
    org_b = org_b_resp.json()

    # Unknown org returns 404.
    assert (
        client.get(
            f"/api/v1/platform/organizations/{uuid.uuid4()}/settings"
        ).status_code
        == 404
    )

    # Platform ADMIN can read default settings provisioned for Org A.
    default_resp = client.get(
        f"/api/v1/platform/organizations/{org_a['id']}/settings"
    )
    assert default_resp.status_code == 200
    defaults = default_resp.json()
    assert defaults["organization_id"] == org_a["id"]
    assert defaults["display_name"] == org_a["name"]
    assert defaults["timezone"] == "UTC"
    assert defaults["default_language"] == "en"
    assert defaults["is_active"] is True
    assert defaults["allow_member_invites"] is True
    assert defaults["allow_public_signup"] is False
    assert defaults["session_timeout_minutes"] == 60
    assert defaults["password_min_length"] == 8
    assert defaults["require_special_character"] is True
    assert defaults["require_number"] is True
    assert defaults["require_uppercase"] is True
    assert defaults["extra_settings"] == {}

    # Lazy default creation for a legacy org inserted directly without settings.
    legacy_org = Organization(
        name=f"Legacy Org {suffix}",
        slug=f"legacy-org-{suffix}",
        status=OrganizationStatus.ACTIVE,
    )
    db_session.add(legacy_org)
    db_session.commit()
    assert db_session.get(OrganizationSettings, legacy_org.id) is None

    lazy_resp = client.get(
        f"/api/v1/platform/organizations/{legacy_org.id}/settings"
    )
    assert lazy_resp.status_code == 200
    assert lazy_resp.json()["display_name"] == legacy_org.name
    assert db_session.get(OrganizationSettings, legacy_org.id) is not None

    # Platform ADMIN can update Org A settings.
    platform_patch = client.patch(
        f"/api/v1/platform/organizations/{org_a['id']}/settings",
        json={
            "website": "https://alpha.example.com",
            "country": "us",
            "password_min_length": 10,
            "allow_public_signup": True,
        },
    )
    assert platform_patch.status_code == 200
    updated = platform_patch.json()
    assert updated["website"] == "https://alpha.example.com/"
    assert updated["country"] == "US"
    assert updated["password_min_length"] == 10
    assert updated["allow_public_signup"] is True

    # Validation failure returns 422 via HTTP.
    bad_patch = client.patch(
        f"/api/v1/platform/organizations/{org_a['id']}/settings",
        json={"timezone": "Invalid/Zone"},
    )
    assert bad_patch.status_code == 422

    # Platform SUPER_ADMIN can also edit any organization's settings (Org B).
    client.cookies.clear()
    _platform_login(client, super_email, platform_pw)
    super_patch = client.patch(
        f"/api/v1/platform/organizations/{org_b['id']}/settings",
        json={"timezone": "Europe/London", "session_timeout_minutes": 90},
    )
    assert super_patch.status_code == 200
    assert super_patch.json()["timezone"] == "Europe/London"
    assert super_patch.json()["session_timeout_minutes"] == 90

    # Platform cookie cannot access /api/v1/org/settings (401).
    assert client.get("/api/v1/org/settings").status_code == 401

    # Add an org ADMIN and a MEMBER to Org A.
    org_admin_email = f"orgadmin-settings.{suffix}@example.com"
    org_admin_pw = "OrgAdminPass!2026"
    assert (
        client.post(
            f"/api/v1/platform/organizations/{org_a['id']}/members",
            json={
                "full_name": "Alpha Admin",
                "email": org_admin_email,
                "password": org_admin_pw,
                "role": "ADMIN",
            },
        ).status_code
        == 201
    )
    member_email = f"member-settings.{suffix}@example.com"
    member_pw = "MemberPass!2026"
    assert (
        client.post(
            f"/api/v1/platform/organizations/{org_a['id']}/members",
            json={
                "full_name": "Alpha Member",
                "email": member_email,
                "password": member_pw,
                "role": "MEMBER",
            },
        ).status_code
        == 201
    )

    # Org OWNER can update Org A settings; Org B remains completely unaffected.
    client.cookies.clear()
    _org_login(client, owner_a_email, owner_a_pw, org_a["slug"])
    owner_patch = client.patch(
        "/api/v1/org/settings",
        json={
            "display_name": "Alpha HQ",
            "phone": "+1 555-010-2000",
            "require_uppercase": False,
        },
    )
    assert owner_patch.status_code == 200
    assert owner_patch.json()["display_name"] == "Alpha HQ"
    assert owner_patch.json()["phone"] == "+1 555-010-2000"
    assert owner_patch.json()["require_uppercase"] is False

    # Org cookie cannot access platform settings endpoint (401).
    assert (
        client.get(
            f"/api/v1/platform/organizations/{org_b['id']}/settings"
        ).status_code
        == 401
    )

    # Org ADMIN can read and update Org A settings.
    client.cookies.clear()
    _org_login(client, org_admin_email, org_admin_pw, org_a["slug"])
    assert client.get("/api/v1/org/settings").status_code == 200
    admin_patch = client.patch(
        "/api/v1/org/settings",
        json={"allow_member_invites": False, "default_language": "fr"},
    )
    assert admin_patch.status_code == 200
    assert admin_patch.json()["allow_member_invites"] is False
    assert admin_patch.json()["default_language"] == "fr"

    # Org MEMBER has read-only access (GET 200, PATCH 403).
    client.cookies.clear()
    _org_login(client, member_email, member_pw, org_a["slug"])
    member_get = client.get("/api/v1/org/settings")
    assert member_get.status_code == 200
    assert member_get.json()["display_name"] == "Alpha HQ"
    assert (
        client.patch(
            "/api/v1/org/settings",
            json={"display_name": "Unauthorized Change"},
        ).status_code
        == 403
    )

    # Verify Org B settings were never altered by Org A edits.
    client.cookies.clear()
    _platform_login(client, super_email, platform_pw)
    org_b_after = client.get(
        f"/api/v1/platform/organizations/{org_b['id']}/settings"
    )
    assert org_b_after.status_code == 200
    assert org_b_after.json()["timezone"] == "Europe/London"
    assert org_b_after.json()["session_timeout_minutes"] == 90
    assert org_b_after.json()["display_name"] == org_b["name"]
