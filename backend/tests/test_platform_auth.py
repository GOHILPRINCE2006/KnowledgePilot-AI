import io
import uuid
from collections.abc import Generator
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.cli.bootstrap_super_admin import main as bootstrap_cli_main
from app.core.config import get_settings
from app.core.security import create_access_token, hash_password, verify_password
from app.db.session import get_db, get_engine
from app.main import app
from app.models.organization import Organization, OrganizationMembership
from app.models.organization_settings import OrganizationSettings
from app.models.user import PlatformRole, User
from app.services.platform_admin import (
    SuperAdminAlreadyExistsError,
    bootstrap_super_admin,
)


@pytest.fixture()
def db_session() -> Generator[Session, None, None]:
    """Provide a real Supabase PostgreSQL session wrapped in a rolled-back transaction."""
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
    """Provide a FastAPI TestClient wired to the transactional Supabase session."""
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


def _create_user_in_session(
    db_session: Session,
    *,
    role: PlatformRole,
    email: str,
    full_name: str,
    password: str,
    is_active: bool = True,
    is_verified: bool = True,
    must_change_password: bool = False,
) -> User:
    user = User(
        full_name=full_name,
        email=email,
        password_hash=hash_password(password),
        platform_role=role,
        is_active=is_active,
        is_verified=is_verified,
        must_change_password=must_change_password,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


PASSWORD_HEADERS = {"X-KP-Password-Change": "1"}
OLD = "Previous!Password42"
NEW = "  Untrimmed River!53  "
CHANGE = {"current_password": OLD, "new_password": NEW, "confirm_new_password": NEW}
PLATFORM = "/api/v1/auth"
WORKSPACE = "/api/v1/org/auth"


@pytest.fixture()
def password_user(db_session: Session) -> User:
    suffix = uuid.uuid4().hex[:10]
    user = _create_user_in_session(
        db_session, role=PlatformRole.ADMIN, email=f"change-{suffix}@example.com",
        full_name="Password Test", password=OLD, must_change_password=True,
    )
    org = Organization(name="Password Test", slug=f"change-{suffix}")
    db_session.add(OrganizationMembership(user=user, organization=org))
    db_session.commit()
    return user


@pytest.mark.parametrize("context", [PLATFORM, WORKSPACE])
def test_change_password_revokes_both_sessions(
    client: TestClient, db_session: Session, password_user: User, context: str, caplog
) -> None:
    user = password_user
    email, old_hash = user.email, user.password_hash
    for path in (PLATFORM, WORKSPACE):
        assert client.post(path + "/login", json={"email": email, "password": OLD}).status_code == 200
        assert client.get(path + "/password-requirements").json()["password_min_length"] == 15
    original_cookies = dict(client.cookies)
    response = client.post(context + "/change-password", json=CHANGE, headers=PASSWORD_HEADERS)
    assert response.status_code == 200
    assert response.json() == {"message": "Password changed. Sign in again."}
    db_session.refresh(user)
    assert user.email == email and not user.must_change_password
    assert user.password_hash.startswith("$argon2id$")
    assert verify_password(NEW, user.password_hash)
    assert not verify_password(NEW.strip(), user.password_hash)
    assert not verify_password(OLD, user.password_hash)
    for secret in (OLD, NEW, user.password_hash, old_hash):
        assert secret not in response.text and secret not in caplog.text

    # Replay copied cookies rather than relying on browser cookie deletion.
    client.cookies.clear()
    client.cookies.update(original_cookies)
    for path in (PLATFORM, WORKSPACE):
        assert client.get(path + "/me").status_code == 401
        assert client.post(path + "/change-password", json=CHANGE, headers=PASSWORD_HEADERS).status_code == 401
    client.cookies.clear()
    for path in (PLATFORM, WORKSPACE):
        assert client.post(path + "/login", json={"email": email, "password": OLD}).status_code == 401
        assert client.post(path + "/login", json={"email": email, "password": NEW}).status_code == 200
        assert client.get(path + "/me").status_code == 200


def test_change_password_rejects_invalid_requests_without_writes(
    client: TestClient, db_session: Session, password_user: User, caplog
) -> None:
    user = password_user
    original = user.password_hash
    other = _create_user_in_session(
        db_session, role=PlatformRole.NONE, email=f"{uuid.uuid4().hex}@example.com",
        full_name="Other User", password=OLD,
    )
    other_hash = other.password_hash
    path = PLATFORM + "/change-password"
    for prefix in (PLATFORM, WORKSPACE):
        assert client.post(prefix + "/change-password", json=CHANGE, headers=PASSWORD_HEADERS).status_code == 401
        assert client.get(prefix + "/password-requirements").status_code == 401
    assert client.post(PLATFORM + "/login", json={"email": user.email, "password": OLD}).status_code == 200
    assert client.post(path, json=CHANGE).status_code == 403
    cross_site = {**PASSWORD_HEADERS, "Origin": "https://attacker.invalid"}
    assert client.post(path, json=CHANGE, headers=cross_site).status_code == 403
    cases = [
        ({"current_password": "incorrect-secret"}, 400),
        ({"confirm_new_password": "mismatch-secret"}, 422),
        ({"user_id": str(other.id)}, 422),
        ({"email": other.email}, 422),
        ({"current_password": {"unexpected": OLD}}, 422),
        ({"current_password": OLD * 10}, 422),
        ({"current_password": OLD * 1000}, 413),
    ]
    for value in (OLD, "weak", " " * 20, "a" * 129, "lowercase without numbers"):
        cases.append(({"new_password": value, "confirm_new_password": value}, 422))
    for overrides, expected in cases:
        response = client.post(path, json={**CHANGE, **overrides}, headers=PASSWORD_HEADERS)
        assert response.status_code == expected
        for secret in (OLD, NEW, original, "incorrect-secret", "mismatch-secret"):
            assert secret not in response.text and secret not in caplog.text
    db_session.refresh(user)
    db_session.refresh(other)
    assert user.password_hash == original and user.must_change_password
    assert other.password_hash == other_hash
    assert user.session_version == 0
    assert client.get(PLATFORM + "/me").status_code == 200


def test_password_commit_error_rolls_back_and_redacts(
    client: TestClient, db_session: Session, password_user: User,
    monkeypatch: pytest.MonkeyPatch, caplog,
) -> None:
    before = password_user.password_hash
    credentials = {"email": password_user.email, "password": OLD}
    assert client.post(PLATFORM + "/login", json=credentials).status_code == 200

    def fail_commit() -> None:
        raise SQLAlchemyError("Simulated failure: " + before)

    monkeypatch.setattr(db_session, "commit", fail_commit)
    response = client.post(PLATFORM + "/change-password", json=CHANGE, headers=PASSWORD_HEADERS)
    assert response.status_code == 503
    assert before not in response.text and before not in caplog.text
    db_session.refresh(password_user)
    assert password_user.password_hash == before
    assert password_user.session_version == 0 and password_user.must_change_password
    assert client.get(PLATFORM + "/me").status_code == 200


def test_password_policy_combines_active_workspaces(
    client: TestClient, db_session: Session, password_user: User,
) -> None:
    extra = Organization(name="Stricter policy", slug=f"strict-{uuid.uuid4().hex}")
    extra.settings = OrganizationSettings(password_min_length=32, require_number=False)
    db_session.add(OrganizationMembership(user=password_user, organization=extra))
    db_session.commit()
    credentials = {"email": password_user.email, "password": OLD}
    assert client.post(PLATFORM + "/login", json=credentials).status_code == 200
    policy = client.get(PLATFORM + "/password-requirements").json()
    assert policy["password_min_length"] == 32 and policy["require_number"]
    assert client.post(PLATFORM + "/change-password", json=CHANGE, headers=PASSWORD_HEADERS).status_code == 422


def test_password_hashing_and_verification() -> None:
    raw = "StrongPass!2026"
    hashed = hash_password(raw)

    assert hashed != raw
    assert hashed.startswith("$argon2")
    assert verify_password(raw, hashed) is True
    assert verify_password("WrongPassword!2026", hashed) is False
    assert verify_password("", hashed) is False
    assert verify_password(raw, "not-a-valid-hash") is False


def test_super_admin_bootstrap_and_duplicate_prevention(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    existing = db_session.scalar(
        select(User).where(User.platform_role == PlatformRole.SUPER_ADMIN)
    )
    if existing is not None:
        with pytest.raises(SuperAdminAlreadyExistsError):
            bootstrap_super_admin(
                db_session,
                email=f"dup-{uuid.uuid4().hex[:8]}@example.com",
                full_name="Duplicate Super Admin",
                password="BootstrapPass!2026",
            )
        return

    email = f"RootAdmin.{uuid.uuid4().hex[:8]}@Example.COM"
    test_session_factory = sessionmaker(
        bind=db_session.bind,
        autoflush=False,
        autocommit=False,
        join_transaction_mode="create_savepoint",
    )
    monkeypatch.setattr(
        "app.cli.bootstrap_super_admin.get_session_factory",
        lambda: test_session_factory,
    )

    # Non-interactive run without credentials must fail safely.
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    monkeypatch.delenv("BOOTSTRAP_SUPER_ADMIN_PASSWORD", raising=False)
    assert bootstrap_cli_main([]) == 1

    # Provision initial SUPER_ADMIN via CLI stdin.
    monkeypatch.setattr("sys.stdin", io.StringIO("BootstrapPass!2026\n"))
    exit_code = bootstrap_cli_main(
        [
            "--email",
            email,
            "--full-name",
            "Platform Root Admin",
            "--password-stdin",
        ]
    )
    assert exit_code == 0

    created = db_session.scalar(
        select(User).where(User.email == email.lower())
    )
    assert created is not None
    assert created.platform_role == PlatformRole.SUPER_ADMIN
    assert created.is_active is True
    assert created.is_verified is True
    assert created.must_change_password is False
    assert created.password_hash != "BootstrapPass!2026"

    # Re-running bootstrap must refuse to create a second SUPER_ADMIN safely.
    monkeypatch.setattr("sys.stdin", io.StringIO("AnotherPass!2026\n"))
    rerun_code = bootstrap_cli_main(
        [
            "--email",
            f"second-{uuid.uuid4().hex[:8]}@example.com",
            "--full-name",
            "Second Super Admin",
            "--password-stdin",
        ]
    )
    assert rerun_code == 0

    super_admins = list(
        db_session.scalars(
            select(User).where(User.platform_role == PlatformRole.SUPER_ADMIN)
        ).all()
    )
    assert len(super_admins) == 1


def test_login_logout_and_invalid_password(
    client: TestClient, db_session: Session
) -> None:
    email = f"super.{uuid.uuid4().hex[:8]}@example.com"
    password = "SuperSecret!2026"
    _create_user_in_session(
        db_session,
        role=PlatformRole.SUPER_ADMIN,
        email=email,
        full_name="Test Super Admin",
        password=password,
    )

    # Wrong password rejected
    bad_login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "WrongPassword!"},
    )
    assert bad_login.status_code == 401
    assert get_settings().auth_cookie_name not in client.cookies

    # Case-insensitive email login succeeds and sets HTTP-only cookie
    ok_login = client.post(
        "/api/v1/auth/login",
        json={"email": email.upper(), "password": password},
    )
    assert ok_login.status_code == 200
    body = ok_login.json()
    assert body["user"]["email"] == email.lower()
    assert body["user"]["platform_role"] == "SUPER_ADMIN"
    assert "password_hash" not in body["user"]
    set_cookie_header = ok_login.headers.get("set-cookie", "").lower()
    assert "httponly" in set_cookie_header

    me_resp = client.get("/api/v1/auth/me")
    assert me_resp.status_code == 200
    assert me_resp.json()["email"] == email.lower()

    # Logout clears cookie and invalidates subsequent session access
    logout_resp = client.post("/api/v1/auth/logout")
    assert logout_resp.status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401


def test_invalid_and_expired_jwt_rejection(
    client: TestClient, db_session: Session
) -> None:
    cookie_name = get_settings().auth_cookie_name
    user = _create_user_in_session(
        db_session,
        role=PlatformRole.ADMIN,
        email=f"jwt.{uuid.uuid4().hex[:8]}@example.com",
        full_name="JWT Test Admin",
        password="AdminPass!2026",
    )

    # Invalid / malformed token
    client.cookies.set(cookie_name, "not.a.valid.jwt")
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/platform/users").status_code == 401

    # Expired token
    expired_token = create_access_token(
        subject=str(user.id),
        role=user.platform_role,
        expires_delta=timedelta(minutes=-5),
    )
    client.cookies.set(cookie_name, expired_token)
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/platform/users").status_code == 401


def test_unauthorized_access_blocked(client: TestClient) -> None:
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/platform/users").status_code == 401
    assert client.get("/api/v1/platform/organizations").status_code == 401
    assert client.get("/api/v1/platform/activity").status_code == 401
    assert (
        client.post(
            "/api/v1/platform/admins",
            json={
                "full_name": "Unauthorized Admin",
                "email": "unauth@example.com",
                "password": "SomePassword!2026",
            },
        ).status_code
        == 401
    )
    assert (
        client.patch(
            f"/api/v1/platform/admins/{uuid.uuid4()}/status",
            json={"is_active": False},
        ).status_code
        == 401
    )


def test_super_admin_admin_permissions_and_escalation_prevention(
    client: TestClient, db_session: Session
) -> None:
    super_email = f"sa.{uuid.uuid4().hex[:8]}@example.com"
    super_password = "SuperPassword!2026"
    super_user = _create_user_in_session(
        db_session,
        role=PlatformRole.SUPER_ADMIN,
        email=super_email,
        full_name="Primary Super Admin",
        password=super_password,
    )

    assert (
        client.post(
            "/api/v1/auth/login",
            json={"email": super_email, "password": super_password},
        ).status_code
        == 200
    )

    # SUPER_ADMIN can view users and organizations; activity endpoint remains deferred (501)
    users_resp = client.get("/api/v1/platform/users")
    assert users_resp.status_code == 200
    assert all("password_hash" not in item for item in users_resp.json())
    assert client.get("/api/v1/platform/organizations").status_code == 200
    assert client.get("/api/v1/platform/activity").status_code == 501

    # SUPER_ADMIN cannot specify platform_role=SUPER_ADMIN when creating ADMIN
    escalation_payload_resp = client.post(
        "/api/v1/platform/admins",
        json={
            "full_name": "Escalated User",
            "email": f"esc.{uuid.uuid4().hex[:8]}@example.com",
            "password": "AdminPassword!2026",
            "platform_role": "SUPER_ADMIN",
        },
    )
    assert escalation_payload_resp.status_code == 422

    # SUPER_ADMIN creates an ADMIN account
    admin_email = f"admin.{uuid.uuid4().hex[:8]}@example.com"
    admin_password = "InitialAdminPass!2026"
    create_admin_resp = client.post(
        "/api/v1/platform/admins",
        json={
            "full_name": "Platform Admin One",
            "email": admin_email,
            "password": admin_password,
        },
    )
    assert create_admin_resp.status_code == 201
    created_admin = create_admin_resp.json()
    assert created_admin["platform_role"] == "ADMIN"
    assert created_admin["is_active"] is True
    assert created_admin["is_verified"] is False
    assert created_admin["must_change_password"] is True
    assert "password_hash" not in created_admin
    assert "password" not in created_admin

    # Duplicate email prevention (case-insensitive)
    dup_resp = client.post(
        "/api/v1/platform/admins",
        json={
            "full_name": "Duplicate Admin",
            "email": admin_email.upper(),
            "password": "AnotherPassword!2026",
        },
    )
    assert dup_resp.status_code == 409

    # SUPER_ADMIN cannot deactivate a SUPER_ADMIN via admin status endpoint
    assert (
        client.patch(
            f"/api/v1/platform/admins/{super_user.id}/status",
            json={"is_active": False},
        ).status_code
        == 403
    )

    # Log in as the newly created ADMIN
    client.post("/api/v1/auth/logout")
    admin_login = client.post(
        "/api/v1/auth/login",
        json={"email": admin_email, "password": admin_password},
    )
    assert admin_login.status_code == 200
    assert admin_login.json()["user"]["platform_role"] == "ADMIN"

    # ADMIN can access permitted platform endpoints
    assert client.get("/api/v1/platform/users").status_code == 200
    assert client.get("/api/v1/platform/organizations").status_code == 200
    assert client.get("/api/v1/platform/activity").status_code == 501

    # ADMIN cannot create another ADMIN or promote anyone to SUPER_ADMIN
    assert (
        client.post(
            "/api/v1/platform/admins",
            json={
                "full_name": "Blocked Admin",
                "email": f"blocked.{uuid.uuid4().hex[:8]}@example.com",
                "password": "BlockedPassword!2026",
            },
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/platform/admins",
            json={
                "full_name": "Blocked Super Admin",
                "email": f"blocked-sa.{uuid.uuid4().hex[:8]}@example.com",
                "password": "BlockedPassword!2026",
                "platform_role": "SUPER_ADMIN",
            },
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/v1/platform/admins/{created_admin['id']}/status",
            json={"is_active": False},
        ).status_code
        == 403
    )

    # SUPER_ADMIN deactivates ADMIN -> existing ADMIN cookie & new login both rejected
    admin_cookie_value = client.cookies.get(get_settings().auth_cookie_name)
    assert admin_cookie_value is not None

    client.post(
        "/api/v1/auth/login",
        json={"email": super_email, "password": super_password},
    )
    deactivate_resp = client.patch(
        f"/api/v1/platform/admins/{created_admin['id']}/status",
        json={"is_active": False},
    )
    assert deactivate_resp.status_code == 200
    assert deactivate_resp.json()["is_active"] is False

    # Re-use ADMIN's existing cookie -> rejected because account is now deactivated
    client.cookies.set(get_settings().auth_cookie_name, admin_cookie_value)
    assert client.get("/api/v1/auth/me").status_code == 403
    assert client.get("/api/v1/platform/users").status_code == 403

    # Deactivated ADMIN cannot log in
    client.cookies.clear()
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"email": admin_email, "password": admin_password},
        ).status_code
        == 403
    )


def test_platform_role_none_blocked_from_platform_login_and_users_list(
    client: TestClient, db_session: Session
) -> None:
    suffix = uuid.uuid4().hex[:8]
    super_email = f"sa-none.{suffix}@example.com"
    super_pw = "SuperStrongPass!2026"
    none_email = f"member-only.{suffix}@example.com"
    none_pw = "MemberStrongPass!2026"

    _create_user_in_session(
        db_session,
        role=PlatformRole.SUPER_ADMIN,
        email=super_email,
        full_name="Super Admin",
        password=super_pw,
    )
    _create_user_in_session(
        db_session,
        role=PlatformRole.NONE,
        email=none_email,
        full_name="Org Only User",
        password=none_pw,
    )

    # platform_role = NONE cannot sign in to platform admin authentication.
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": none_email, "password": none_pw},
    )
    assert login_resp.status_code == 403
    assert get_settings().auth_cookie_name not in client.cookies

    # Platform users list only returns SUPER_ADMIN and ADMIN accounts.
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"email": super_email, "password": super_pw},
        ).status_code
        == 200
    )
    users_resp = client.get("/api/v1/platform/users")
    assert users_resp.status_code == 200
    emails = {item["email"] for item in users_resp.json()}
    assert super_email in emails
    assert none_email not in emails


def test_health_endpoint_remains_functional(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "KnowledgePilot AI",
    }
