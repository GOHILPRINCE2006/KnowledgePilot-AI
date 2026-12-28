import uuid
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import OrgContext
from app.core.config import get_settings
from app.core.security import hash_password
from app.db.session import get_db, get_engine
from app.main import app
from app.models.department import Department
from app.models.organization import Organization, OrganizationMembership, OrganizationRole
from app.models.user import PlatformRole, User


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


DEPARTMENTS = "/api/v1/org/departments"


@pytest.fixture()
def department_login(client: TestClient, db_session: Session):
    """Use real org cookies, including a platform admin with no org management rights."""
    suffix = uuid.uuid4().hex[:10]
    password = "DepartmentTest!2026"
    orgs = [Organization(name=name, slug=f"{name}-{suffix}") for name in ("alpha", "beta")]
    users = {}
    for role in OrganizationRole:
        user = _create_user(
            db_session,
            role=PlatformRole.ADMIN if role == OrganizationRole.EMPLOYEE else PlatformRole.NONE,
            email=f"{role.value.lower()}-{suffix}@example.com",
            password=password,
            full_name=f"Test {role.name}",
        )
        users[role] = user
        db_session.add(OrganizationMembership(organization=orgs[0], user=user, role=role))
    db_session.add(OrganizationMembership(
        organization=orgs[1], user=users[OrganizationRole.OWNER], role=OrganizationRole.OWNER
    ))
    db_session.commit()

    def login(role=OrganizationRole.OWNER, org_index=0):
        client.cookies.clear()
        org = orgs[org_index]
        result = client.post("/api/v1/org/auth/login", json={
            "email": users[role].email, "password": password, "organization_slug": org.slug,
        })
        assert result.status_code == 200
        return str(org.id)

    return login


@pytest.fixture()
def manager_setup(client: TestClient, department_login):
    department_login()
    paths = []
    for name in ("Engineering", "Research"):
        item = client.post(DEPARTMENTS, json={"name": name}).json()
        paths.append(f"{DEPARTMENTS}/{item['id']}/managers")
    manager = client.get(paths[0] + "/available").json()["items"][0]["membership_id"]
    return paths[0], paths[1], manager


def test_department_manager_batch_and_removal(client: TestClient, manager_setup, department_login) -> None:
    first, second, manager = manager_setup
    other = client.post("/api/v1/org/members", json={
        "full_name": "Second Manager", "role": "ADMIN",
        "email": f"{uuid.uuid4().hex}@example.com", "password": "SecondManager!2026",
    }).json()["id"]
    assert client.post(first, json={"membership_ids": [manager, manager]}).status_code == 409
    assert client.post(first, json={"membership_ids": []}).status_code == 422
    assert client.post(first, json={"membership_ids": [manager]}).status_code == 201
    assert client.post(second, json={"membership_ids": [other, manager]}).status_code == 409
    assert client.get(second).json()["items"] == []
    assert client.delete(f"{second}/{manager}").status_code == 404
    assert client.delete(f"{first}/{manager}").status_code == 204
    result = client.post(second, json={"membership_ids": [other, manager]})
    assert result.status_code == 201
    assert {m["membership_id"] for m in result.json()["items"]} == {manager, other}
    assert client.get(first + "/available").json()["items"] == []
    assert client.delete(f"{second}/{manager}").status_code == 204
    assert client.get(first + "/available").json()["items"][0]["membership_id"] == manager
    assert client.get(second).json()["items"][0]["membership_id"] == other
    # A peer Manager cannot bypass assignment protection through membership APIs.
    department_login(OrganizationRole.MANAGER)
    member_path = f"/api/v1/org/members/{other}"
    assert client.patch(member_path, json={"role": "MEMBER"}).status_code == 403
    assert client.patch(member_path, json={"is_active": False}).status_code == 403
    assert client.delete(member_path).status_code == 403
    department_login()
    assert client.patch(member_path, json={"is_active": False}).status_code == 200
    assert client.patch(member_path, json={"is_active": True}).status_code == 200
    assert client.get(second).json()["items"] == []


def test_assignment_validates_membership_and_tenant(client: TestClient, manager_setup, department_login):
    first, _, manager = manager_setup
    for role in ("MEMBER", "OWNER"):
        member = client.get("/api/v1/org/members", params={"role": role}).json()["items"][0]
        assert client.post(first, json={"membership_ids": [member["id"]]}).status_code == 409
    department_login(org_index=1)
    foreign = client.post(DEPARTMENTS, json={"name": "Beta"}).json()
    foreign_path = f"{DEPARTMENTS}/{foreign['id']}/managers"
    assert client.post(foreign_path, json={"membership_ids": [manager]}).status_code == 409
    assert client.get(first).status_code == 404
    assert client.get(first + "/available").status_code == 404
    assert client.post(first, json={"membership_ids": [manager]}).status_code == 404
    assert client.delete(f"{first}/{manager}").status_code == 404
    department_login()
    assert client.get(first).json()["items"] == []
    assert client.patch(f"/api/v1/org/members/{manager}", json={"is_active": False}).status_code == 200
    assert client.get(first + "/available").json()["items"] == []
    assert client.post(first, json={"membership_ids": [manager]}).status_code == 409


@pytest.mark.parametrize("role", [OrganizationRole.MANAGER, OrganizationRole.EMPLOYEE])
def test_assignment_owner_only(client: TestClient, manager_setup, department_login, role):
    first, second, manager = manager_setup
    assert client.post(first, json={"membership_ids": [manager]}).status_code == 201
    department_login(role)
    assert client.get(first + "/available").status_code == 403
    assert client.post(second, json={"membership_ids": [manager]}).status_code == 403
    assert client.delete(f"{first}/{manager}").status_code == 403
    assert client.patch(first.removesuffix("/managers"), json={"name": "Changed"}).status_code == 403
    row = client.get(first).json()["items"][0]
    assert row["membership_id"] == manager and row["email"] is None
    client.cookies.clear()
    assert client.get(first).status_code == 401


def test_delegated_department_authority(
    client: TestClient, db_session: Session, manager_setup,
):
    first, second, manager = manager_setup
    assert client.post(first, json={"membership_ids": [manager]}).status_code == 201
    membership = db_session.get(OrganizationMembership, uuid.UUID(manager))
    current = membership.managed_department
    other = db_session.get(Department, uuid.UUID(client.get(second).json()["department_id"]))
    context = OrgContext(membership.user, membership.organization, membership)
    assert context.can_manage_department(current)
    assert not context.can_manage_department(other)
    owner = db_session.scalar(select(OrganizationMembership).where(
        OrganizationMembership.organization_id == membership.organization_id,
        OrganizationMembership.role == OrganizationRole.OWNER,
    ))
    owner_context = OrgContext(owner.user, owner.organization, owner)
    assert owner_context.can_manage_department(current) and owner_context.can_manage_department(other)
    foreign = Department(organization_id=uuid.uuid4(), name="Foreign", is_active=True)
    assert not owner_context.can_manage_department(foreign)
    assert not context.can_manage_department(foreign)
    assert client.patch(first.removesuffix("/managers") + "/deactivate").status_code == 200
    assert not context.can_manage_department(current)
    assert client.post(first, json={"membership_ids": [manager]}).status_code == 409
    assert client.delete(f"{first}/{manager}").status_code == 204
    assert client.post(second, json={"membership_ids": [manager]}).status_code == 201
    assert client.patch(f"/api/v1/org/members/{manager}", json={"role": "MEMBER"}).status_code == 200
    assert client.get(second).json()["items"] == []
    assert not context.can_manage_department(other)


def test_department_lifecycle(client: TestClient, department_login) -> None:
    org_id = department_login()
    created = client.post(DEPARTMENTS, json={"name": "  Research  ", "description": "Labs"})
    assert created.status_code == 201
    item = created.json()
    assert item["organization_id"] == org_id
    assert item["name"] == "Research" and item["is_active"]
    path = f"{DEPARTMENTS}/{item['id']}"
    assert client.get(path).json() == item
    assert client.post(DEPARTMENTS, json={"name": " research "}).status_code == 409
    assert client.post(DEPARTMENTS, json={"name": "Finance"}).status_code == 201
    page = client.get(DEPARTMENTS, params={"limit": 1, "offset": 1}).json()
    assert page["total"] == 2 and page["items"] == [item]

    assert client.patch(path, json={"name": "FINANCE"}).status_code == 409
    assert client.get(path).json() == item
    renamed = client.patch(path, json={"name": "Engineering"}).json()
    assert renamed["name"] == "Engineering" and renamed["description"] == "Labs"
    assert client.patch(path, json={"description": None}).json()["description"] is None
    for _ in range(2):
        assert client.patch(path + "/deactivate").json()["is_active"] is False
    assert client.get(path).json()["is_active"] is False
    assert client.post(DEPARTMENTS, json={"name": "Engineering"}).status_code == 409
    active = client.get(DEPARTMENTS, params={"is_active": True}).json()
    assert active["total"] == 1 and active["items"][0]["name"] == "Finance"
    inactive = client.get(DEPARTMENTS, params={"is_active": False}).json()
    assert inactive["total"] == 1 and inactive["items"][0]["id"] == item["id"]


@pytest.mark.parametrize("role", [OrganizationRole.MANAGER, OrganizationRole.EMPLOYEE])
def test_department_read_only_members(client: TestClient, department_login, role) -> None:
    department_login()
    item = client.post(DEPARTMENTS, json={"name": "Operations"}).json()
    path = f"{DEPARTMENTS}/{item['id']}"
    department_login(role)
    assert client.get(DEPARTMENTS).json()["items"] == [item]
    assert client.post(DEPARTMENTS, json={"name": "Sales"}).status_code == 403
    assert client.patch(path, json={"name": "Sales"}).status_code == 403
    assert client.patch(path + "/deactivate").status_code == 403
    assert client.get(path).json() == item


def test_department_tenant_isolation(client: TestClient, department_login) -> None:
    first_org = department_login()
    item = client.post(DEPARTMENTS, json={"name": "Sales"}).json()
    path = f"{DEPARTMENTS}/{item['id']}"
    # Even an Owner of both tenants can only use the current cookie's organization.
    second_org = department_login(org_index=1)
    assert client.get(DEPARTMENTS).json()["total"] == 0
    assert client.get(path).status_code == 404
    assert client.patch(path, json={"name": "Other"}).status_code == 404
    assert client.patch(path + "/deactivate").status_code == 404
    assert client.post(DEPARTMENTS, json={"name": "Sales", "organization_id": first_org}).status_code == 422
    same_name = client.post(DEPARTMENTS, json={"name": "Sales"})
    assert same_name.status_code == 201 and same_name.json()["organization_id"] == second_org
    department_login()
    assert client.get(DEPARTMENTS).json()["items"] == [item]


def test_department_auth_and_validation(client: TestClient, department_login) -> None:
    path = f"{DEPARTMENTS}/{uuid.uuid4()}"
    assert client.get(DEPARTMENTS).status_code == 401
    assert client.get(path).status_code == 401
    assert client.post(DEPARTMENTS, json={"name": "Sales"}).status_code == 401
    assert client.patch(path, json={"name": "Sales"}).status_code == 401
    assert client.patch(path + "/deactivate").status_code == 401
    department_login()
    for name in ("   ", "x" * 151, "Sales\x00", None):
        assert client.post(DEPARTMENTS, json={"name": name}).status_code == 422
    for patch in ({}, {"name": None}, {"is_active": False}, {"organization_id": str(uuid.uuid4())}):
        assert client.patch(path, json=patch).status_code == 422


def test_organization_endpoints_require_auth(client: TestClient) -> None:
    org_id = uuid.uuid4()
    membership_id = uuid.uuid4()

    assert client.get("/api/v1/platform/organizations").status_code == 401
    assert (
        client.post(
            "/api/v1/platform/organizations",
            json={"name": "Acme Corp"},
        ).status_code
        == 401
    )
    assert client.get(f"/api/v1/platform/organizations/{org_id}").status_code == 401
    assert (
        client.patch(
            f"/api/v1/platform/organizations/{org_id}",
            json={"name": "Acme Updated"},
        ).status_code
        == 401
    )
    assert (
        client.patch(
            f"/api/v1/platform/organizations/{org_id}/status",
            json={"status": "SUSPENDED"},
        ).status_code
        == 401
    )
    assert (
        client.get(f"/api/v1/platform/organizations/{org_id}/members").status_code
        == 401
    )
    assert (
        client.post(
            f"/api/v1/platform/organizations/{org_id}/members",
            json={
                "full_name": "Jane Doe",
                "email": "jane@acme.example.com",
                "password": "StrongPassword!2026",
            },
        ).status_code
        == 401
    )
    assert (
        client.patch(
            f"/api/v1/platform/organizations/{org_id}/members/{membership_id}",
            json={"role": "ADMIN"},
        ).status_code
        == 401
    )
    assert (
        client.delete(
            f"/api/v1/platform/organizations/{org_id}/members/{membership_id}"
        ).status_code
        == 401
    )

    assert client.get("/api/v1/org/auth/me").status_code == 401
    assert client.get("/api/v1/org/members").status_code == 401


def test_organization_lifecycle_and_permissions(
    client: TestClient, db_session: Session
) -> None:
    suffix = uuid.uuid4().hex[:8]
    super_email = f"sa-org.{suffix}@example.com"
    admin_email = f"admin-org.{suffix}@example.com"
    password = "StrongPlatformPass!2026"

    _create_user(
        db_session,
        role=PlatformRole.SUPER_ADMIN,
        email=super_email,
        password=password,
        full_name="Root Super Admin",
    )
    platform_admin = _create_user(
        db_session,
        role=PlatformRole.ADMIN,
        email=admin_email,
        password=password,
        full_name="Platform Admin",
    )

    # Platform ADMIN can create and edit an organization, including initial OWNER.
    _platform_login(client, admin_email, password)
    create_resp = client.post(
        "/api/v1/platform/organizations",
        json={
            "name": f"Acme Knowledge {suffix}",
            "description": "Enterprise pilot tenant",
            "contact_email": f"OPS-{suffix}@ACME.EXAMPLE.COM",
            "domain": "ACME.EXAMPLE.COM.",
            "initial_owner": {
                "full_name": "Alice Org Owner",
                "email": f"alice.{suffix}@acme.example.com",
                "password": "AlicePassword!2026",
            },
        },
    )
    assert create_resp.status_code == 201
    org = create_resp.json()
    org_id = org["id"]
    assert org["slug"] == f"acme-knowledge-{suffix}"
    assert org["contact_email"] == f"ops-{suffix}@acme.example.com"
    assert org["domain"] == "acme.example.com"
    assert org["status"] == "ACTIVE"
    assert org["member_count"] == 1
    assert org["created_by_id"] == str(platform_admin.id)

    # Duplicate slug is rejected with 409.
    dup_resp = client.post(
        "/api/v1/platform/organizations",
        json={"name": "Another Acme", "slug": org["slug"]},
    )
    assert dup_resp.status_code == 409

    # Platform ADMIN can edit metadata and clear optional fields explicitly.
    edit_resp = client.patch(
        f"/api/v1/platform/organizations/{org_id}",
        json={"name": f"Acme Global {suffix}", "description": None},
    )
    assert edit_resp.status_code == 200
    assert edit_resp.json()["name"] == f"Acme Global {suffix}"
    assert edit_resp.json()["description"] is None
    assert edit_resp.json()["domain"] == "acme.example.com"

    # PATCH metadata endpoint rejects status field to prevent permission bypass.
    bypass_resp = client.patch(
        f"/api/v1/platform/organizations/{org_id}",
        json={"status": "SUSPENDED"},
    )
    assert bypass_resp.status_code == 422

    # Platform ADMIN cannot suspend/activate organizations (SUPER_ADMIN only).
    admin_suspend = client.patch(
        f"/api/v1/platform/organizations/{org_id}/status",
        json={"status": "SUSPENDED", "reason": "Billing hold"},
    )
    assert admin_suspend.status_code == 403

    # Search and filter organizations.
    search_resp = client.get(
        "/api/v1/platform/organizations",
        params={"search": suffix, "status": "ACTIVE", "limit": 10, "offset": 0},
    )
    assert search_resp.status_code == 200
    assert search_resp.json()["total"] == 1
    assert search_resp.json()["items"][0]["id"] == org_id

    # SUPER_ADMIN can suspend and re-activate the organization.
    client.post("/api/v1/auth/logout")
    _platform_login(client, super_email, password)

    suspend_resp = client.patch(
        f"/api/v1/platform/organizations/{org_id}/status",
        json={"status": "SUSPENDED", "reason": "Compliance review"},
    )
    assert suspend_resp.status_code == 200
    assert suspend_resp.json()["status"] == "SUSPENDED"
    assert suspend_resp.json()["status_reason"] == "Compliance review"

    reactivate_resp = client.patch(
        f"/api/v1/platform/organizations/{org_id}/status",
        json={"status": "ACTIVE"},
    )
    assert reactivate_resp.status_code == 200
    assert reactivate_resp.json()["status"] == "ACTIVE"
    assert reactivate_resp.json()["status_reason"] is None


def test_unified_identity_roles_and_org_isolation(
    client: TestClient, db_session: Session
) -> None:
    suffix = uuid.uuid4().hex[:8]
    super_email = f"sa-mem.{suffix}@example.com"
    super_password = "SuperStrongPass!2026"
    platform_admin_email = f"padmin.{suffix}@example.com"
    platform_admin_pw = "PlatformAdminPass!2026"

    _create_user(
        db_session,
        role=PlatformRole.SUPER_ADMIN,
        email=super_email,
        password=super_password,
        full_name="Super Admin",
    )
    platform_admin = _create_user(
        db_session,
        role=PlatformRole.ADMIN,
        email=platform_admin_email,
        password=platform_admin_pw,
        full_name="Platform Admin Member",
    )
    _platform_login(client, super_email, super_password)

    # Create two organizations with initial OWNERs.
    google_owner_email = f"owner-google.{suffix}@google.example.com"
    google_owner_pw = "GoogleOwnerPass!2026"
    google_org = client.post(
        "/api/v1/platform/organizations",
        json={
            "name": f"Google {suffix}",
            "initial_owner": {
                "full_name": "Google Owner",
                "email": google_owner_email,
                "password": google_owner_pw,
            },
        },
    ).json()

    msft_org = client.post(
        "/api/v1/platform/organizations",
        json={
            "name": f"Microsoft {suffix}",
            "initial_owner": {
                "full_name": "Microsoft Owner",
                "email": f"owner-msft.{suffix}@microsoft.example.com",
                "password": "MsftOwnerPass!2026",
            },
        },
    ).json()

    # Adding a brand-new user without a password returns 422.
    no_pw_resp = client.post(
        f"/api/v1/platform/organizations/{google_org['id']}/members",
        json={
            "full_name": "No Password User",
            "email": f"nopw.{suffix}@google.example.com",
            "role": "MEMBER",
        },
    )
    assert no_pw_resp.status_code == 422

    # One user with platform_role = NONE can be OWNER of Google and MEMBER of Microsoft.
    multi_email = f"multi.{suffix}@shared.example.com"
    multi_pw = "SharedIdentityPass!2026"
    google_owner_resp = client.post(
        f"/api/v1/platform/organizations/{google_org['id']}/members",
        json={
            "full_name": "Multi Org Person",
            "email": multi_email,
            "password": multi_pw,
            "role": "OWNER",
        },
    )
    assert google_owner_resp.status_code == 201
    google_membership = google_owner_resp.json()
    assert google_membership["user"]["platform_role"] == "NONE"
    assert google_membership["role"] == "OWNER"
    assert google_membership["invited_by"] is not None
    assert "joined_at" in google_membership
    assert "password_hash" not in google_membership["user"]

    # Duplicate membership in same organization returns 409.
    dup_member_resp = client.post(
        f"/api/v1/platform/organizations/{google_org['id']}/members",
        json={
            "full_name": "Multi Org Person",
            "email": multi_email.upper(),
            "role": "MEMBER",
        },
    )
    assert dup_member_resp.status_code == 409

    # Attach the SAME unified user to Microsoft as MEMBER (no password required).
    msft_member_resp = client.post(
        f"/api/v1/platform/organizations/{msft_org['id']}/members",
        json={
            "full_name": "Multi Org Person",
            "email": multi_email,
            "role": "MEMBER",
        },
    )
    assert msft_member_resp.status_code == 201
    msft_membership = msft_member_resp.json()
    assert msft_membership["user_id"] == google_membership["user_id"]
    assert msft_membership["user"]["platform_role"] == "NONE"
    assert msft_membership["role"] == "MEMBER"

    # Exactly one record exists in unified users table for that email.
    user_count = db_session.scalar(
        select(func.count(User.id)).where(User.email == multi_email)
    )
    assert user_count == 1

    # One user with platform_role = ADMIN can also be a MEMBER of Google (independent roles).
    padmin_member_resp = client.post(
        f"/api/v1/platform/organizations/{google_org['id']}/members",
        json={
            "full_name": platform_admin.full_name,
            "email": platform_admin_email,
            "role": "MEMBER",
        },
    )
    assert padmin_member_resp.status_code == 201
    padmin_membership = padmin_member_resp.json()
    assert padmin_membership["user_id"] == str(platform_admin.id)
    assert padmin_membership["user"]["platform_role"] == "ADMIN"
    assert padmin_membership["role"] == "MEMBER"

    # Platform JWT cookie cannot be used to access org endpoints.
    assert client.get("/api/v1/org/auth/me").status_code == 401
    assert client.get("/api/v1/org/members").status_code == 401

    # Platform ADMIN can still sign into BOTH platform and org with the SAME credentials.
    client.cookies.clear()
    _platform_login(client, platform_admin_email, platform_admin_pw)
    assert client.get("/api/v1/platform/organizations").status_code == 200
    assert (
        client.post(
            "/api/v1/org/auth/login",
            json={
                "email": platform_admin_email,
                "password": platform_admin_pw,
                "organization_slug": google_org["slug"],
            },
        ).status_code
        == 200
    )
    # Platform ADMIN who is only MEMBER in Google still cannot manage Google members via /org.
    assert client.get("/api/v1/org/members").status_code == 403

    # Multi-org NONE user cannot sign into platform login (403).
    client.cookies.clear()
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"email": multi_email, "password": multi_pw},
        ).status_code
        == 403
    )

    # Multi-org user must pass organization_slug when logging in to org auth.
    ambiguous_login = client.post(
        "/api/v1/org/auth/login",
        json={"email": multi_email, "password": multi_pw},
    )
    assert ambiguous_login.status_code == 409

    # Log in as Multi Org Person in Microsoft (MEMBER role).
    msft_login = client.post(
        "/api/v1/org/auth/login",
        json={
            "email": multi_email,
            "password": multi_pw,
            "organization_slug": msft_org["slug"],
        },
    )
    assert msft_login.status_code == 200
    assert msft_login.json()["membership"]["role"] == "MEMBER"
    assert "httponly" in msft_login.headers.get("set-cookie", "").lower()

    # Org JWT cookie cannot access platform endpoints.
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/platform/organizations").status_code == 401
    assert client.get("/api/v1/org/members").status_code == 403

    # Employee privileges are scoped to Microsoft, even for an Owner elsewhere.
    members = "/api/v1/org/members"
    me = client.get("/api/v1/org/auth/me")
    assert me.status_code == 200
    assert me.json()["membership"]["role"] == "MEMBER"
    assert client.get("/api/v1/org/settings").status_code == 200
    assert client.patch("/api/v1/org/settings", json={"default_language": "fr"}).status_code == 403
    for role in ("ADMIN", "OWNER"):
        assert client.patch(f"{members}/{msft_membership['id']}", json={"role": role}).status_code == 403
    assert client.patch(f"{members}/{google_membership['id']}", json={"role": "MEMBER"}).status_code == 403
    assert client.post(members, json={"full_name": "New User", "email": multi_email, "role": "OWNER"}).status_code == 403

    # Log in as Multi Org Person in Google (OWNER role) -> can invite an org ADMIN.
    client.post("/api/v1/org/auth/logout")
    google_login = client.post(
        "/api/v1/org/auth/login",
        json={
            "email": multi_email,
            "password": multi_pw,
            "organization_slug": google_org["slug"],
        },
    )
    assert google_login.status_code == 200
    assert google_login.json()["membership"]["role"] == "OWNER"

    org_admin_email = f"orgadmin.{suffix}@google.example.com"
    org_admin_pw = "GoogleOrgAdminPass!2026"
    invite_resp = client.post(
        "/api/v1/org/members",
        json={
            "full_name": "Google Org Admin",
            "email": org_admin_email,
            "password": org_admin_pw,
            "role": "ADMIN",
        },
    )
    assert invite_resp.status_code == 201
    org_admin_membership = invite_resp.json()
    assert org_admin_membership["invited_by"] == google_membership["user_id"]

    # Owner can create an Employee (default role) and promote them to Manager.
    employee = client.post(members, json={
        "full_name": "New Employee",
        "email": f"employee.{suffix}@example.com",
        "password": "EmployeePass!2026",
    })
    assert employee.status_code == 201
    assert employee.json()["role"] == "MEMBER"
    employee_path = f"{members}/{employee.json()['id']}"
    assert client.patch(employee_path, json={"role": "ADMIN"}).json()["role"] == "ADMIN"

    # OWNER cannot demote/deactivate/remove themselves.
    assert (
        client.patch(
            f"/api/v1/org/members/{google_membership['id']}",
            json={"role": "MEMBER"},
        ).status_code
        == 400
    )
    assert (
        client.patch(
            f"/api/v1/org/members/{google_membership['id']}",
            json={"is_active": False},
        ).status_code
        == 400
    )
    assert (
        client.delete(f"/api/v1/org/members/{google_membership['id']}").status_code
        == 400
    )

    # OWNER of Google cannot modify or remove memberships in Microsoft.
    assert (
        client.patch(
            f"/api/v1/org/members/{msft_membership['id']}",
            json={"is_active": False},
        ).status_code
        == 404
    )
    assert (
        client.delete(f"/api/v1/org/members/{msft_membership['id']}").status_code == 404
    )

    # Org ADMIN cannot assign OWNER role or modify/remove an OWNER.
    client.post("/api/v1/org/auth/logout")
    org_admin_login = client.post(
        "/api/v1/org/auth/login",
        json={"email": org_admin_email, "password": org_admin_pw},
    )
    assert org_admin_login.status_code == 200
    assert (
        client.post(
            "/api/v1/org/members",
            json={
                "full_name": "Escalated Owner",
                "email": f"esc-owner.{suffix}@google.example.com",
                "password": "EscalatedPassword!2026",
                "role": "OWNER",
            },
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/v1/org/members/{google_membership['id']}",
            json={"role": "MEMBER"},
        ).status_code
        == 403
    )
    assert (
        client.delete(f"/api/v1/org/members/{google_membership['id']}").status_code
        == 403
    )

    # A Manager can assign Employee but cannot promote anyone to Owner.
    assert client.patch(employee_path, json={"role": "OWNER"}).status_code == 403
    assert client.patch(employee_path, json={"role": "MEMBER"}).json()["role"] == "MEMBER"
    employees = client.get(members, params={"role": "MEMBER"}).json()["items"]
    assert employee.json()["id"] in {item["id"] for item in employees}
    assert all(item["role"] == "MEMBER" for item in employees)
    assert client.patch(f"{members}/{msft_membership['id']}", json={"role": "ADMIN"}).status_code == 404

    # Removing a membership keeps the unified user record and other org memberships intact.
    google_admin_cookie = client.cookies.get(get_settings().org_auth_cookie_name)
    assert google_admin_cookie is not None
    client.cookies.clear()
    _platform_login(client, super_email, super_password)
    assert (
        client.delete(
            f"/api/v1/platform/organizations/{google_org['id']}/members/{google_membership['id']}"
        ).status_code
        == 204
    )
    assert (
        db_session.scalar(select(func.count(User.id)).where(User.email == multi_email))
        == 1
    )

    # Suspending Google blocks existing Google session cookie.
    assert (
        client.patch(
            f"/api/v1/platform/organizations/{google_org['id']}/status",
            json={"status": "SUSPENDED", "reason": "Suspended for test"},
        ).status_code
        == 200
    )
    client.cookies.set(get_settings().org_auth_cookie_name, google_admin_cookie)
    assert client.get("/api/v1/org/auth/me").status_code == 403

    # Multi Org Person can still sign into active Microsoft (auto-resolved after removal from Google).
    client.cookies.clear()
    msft_after = client.post(
        "/api/v1/org/auth/login",
        json={"email": multi_email, "password": multi_pw},
    )
    assert msft_after.status_code == 200
    assert msft_after.json()["organization"]["id"] == msft_org["id"]
    assert msft_after.json()["membership"]["role"] == "MEMBER"
