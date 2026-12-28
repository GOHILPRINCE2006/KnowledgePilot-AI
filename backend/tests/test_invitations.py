import re
import uuid
from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings, Settings
from app.core.security import (
    generate_invitation_token,
    hash_invitation_token,
    hash_password,
    verify_invitation_token,
    verify_password,
)
from app.db.session import get_db, get_engine
from app.main import app
from app.models.organization import Organization, OrganizationMembership, OrganizationRole
from app.models.organization_invitation import (
    InvitationStatus,
    OrganizationInvitation,
)
from app.models.user import PlatformRole, User
from app.services.email import (
    build_invitation_url,
    EmailMessage,
    render_organization_invitation_email,
    SMTPEmailSender,
)

_TOKEN_URL_RE = re.compile(r"/invite/([A-Za-z0-9_\-]+)")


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
    monkeypatch.setenv("FRONTEND_BASE_URL", "https://app.knowledgepilot.example.com")
    monkeypatch.setenv("INVITATION_EXPIRE_HOURS", "48")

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


def _extract_token(message: EmailMessage) -> str:
    match = _TOKEN_URL_RE.search(message.text_body)
    assert match is not None, "Invitation URL token missing from email body"
    return match.group(1)


def test_manager_cannot_replace_inactive_owner_with_employee(
    client: TestClient, db_session: Session
) -> None:
    suffix = uuid.uuid4().hex[:8]
    org = Organization(name="Role checks", slug=f"role-checks-{suffix}")
    password = "ExamplePassword!2026"
    manager, owner = [
        _create_user(
            db_session, role=PlatformRole.NONE, full_name=name,
            email=f"{name}.{suffix}@example.com", password=password,
        )
        for name in ("Manager", "Owner")
    ]
    db_session.add(OrganizationMembership(
        organization=org, user=manager, role=OrganizationRole.MANAGER,
    ))
    db_session.commit()
    _org_login(client, manager.email, password, org.slug)
    with patch("app.api.org.send_email_in_background") as send:
        response = client.post("/api/v1/org/invitations", json={"email": owner.email})
    assert response.status_code == 201
    assert response.json()["role"] == OrganizationRole.EMPLOYEE.value == "MEMBER"
    token = _extract_token(send.call_args.args[0])

    # The target became an inactive Owner after the Manager sent the invitation.
    membership = OrganizationMembership(
        organization=org, user=owner, role=OrganizationRole.OWNER, is_active=False,
    )
    db_session.add(membership)
    db_session.commit()
    assert client.post("/api/v1/invitations/accept", json={"token": token}).status_code == 409
    db_session.refresh(membership)
    assert not membership.is_active and membership.role == OrganizationRole.OWNER
    assert client.post("/api/v1/org/invitations", json={"email": owner.email}).status_code == 403


def test_token_generation_and_constant_time_verification() -> None:
    raw_one, hash_one = generate_invitation_token()
    raw_two, hash_two = generate_invitation_token()

    assert raw_one != raw_two
    assert hash_one != hash_two
    assert raw_one != hash_one
    assert len(hash_one) == 64
    assert hash_one == hash_invitation_token(raw_one)
    assert verify_invitation_token(raw_one, hash_one) is True
    assert verify_invitation_token(raw_two, hash_one) is False
    assert verify_invitation_token("", hash_one) is False
    assert verify_invitation_token(raw_one, "") is False


def test_email_template_escaping_and_smtp_sender() -> None:
    expires_at = datetime(2027, 1, 15, 12, 0, tzinfo=timezone.utc)
    url = build_invitation_url("tok_abc_123")
    assert url.endswith("/invite/tok_abc_123")

    message = render_organization_invitation_email(
        to_email="newuser@example.com",
        organization_name="Acme <Corp> & Co",
        inviter_name="Alice <Owner>",
        role="ADMIN",
        invitation_url=url,
        expires_at=expires_at,
    )
    assert "Acme <Corp> & Co" in message.subject
    assert url in message.text_body
    assert "Acme &lt;Corp&gt; &amp; Co" in message.html_body
    assert "<script>" not in message.html_body
    assert "Alice &lt;Owner&gt;" in message.html_body

    fake_settings = Settings(
        database_url="",
        jwt_secret_key="x" * 32,
        jwt_algorithm="HS256",
        jwt_expire_minutes=60,
        environment="test",
        auth_cookie_name="kp_access_token",
        org_auth_cookie_name="kp_org_access_token",
        auth_cookie_secure=False,
        auth_cookie_samesite="lax",
        frontend_base_url="https://app.example.com",
        invitation_expire_hours=72,
        email_provider="smtp",
        smtp_host="smtp.example.com",
        smtp_port=587,
        smtp_username="mailer",
        smtp_password="secret",
        smtp_from_email="noreply@example.com",
        smtp_from_name="KnowledgePilot AI",
        smtp_use_tls=True,
        smtp_use_ssl=False,
    )

    mock_server = MagicMock()
    mock_smtp_cls = MagicMock()
    mock_smtp_cls.return_value.__enter__.return_value = mock_server

    with patch("app.services.email.smtplib.SMTP", mock_smtp_cls):
        SMTPEmailSender(fake_settings).send(message)

    mock_smtp_cls.assert_called_once_with("smtp.example.com", 587, timeout=15)
    mock_server.starttls.assert_called_once()
    mock_server.login.assert_called_once_with("mailer", "secret")
    mock_server.send_message.assert_called_once()
    sent_mime = mock_server.send_message.call_args.args[0]
    assert sent_mime["To"] == "newuser@example.com"
    assert sent_mime["Subject"] == message.subject


def test_invitation_endpoints_require_auth(client: TestClient) -> None:
    org_id = uuid.uuid4()
    inv_id = uuid.uuid4()

    assert (
        client.post(
            "/api/v1/org/invitations",
            json={"email": "invitee@example.com", "role": "MEMBER"},
        ).status_code
        == 401
    )
    assert client.get("/api/v1/org/invitations").status_code == 401
    assert (
        client.post(f"/api/v1/org/invitations/{inv_id}/resend").status_code == 401
    )
    assert (
        client.post(f"/api/v1/org/invitations/{inv_id}/revoke").status_code == 401
    )
    assert (
        client.get(
            f"/api/v1/platform/organizations/{org_id}/invitations"
        ).status_code
        == 401
    )


def test_full_invitation_lifecycle_onboarding_security_and_isolation(
    client: TestClient, db_session: Session
) -> None:
    suffix = uuid.uuid4().hex[:8]
    super_email = f"sa-inv.{suffix}@example.com"
    platform_pw = "StrongPlatformPass!2026"
    _create_user(
        db_session,
        role=PlatformRole.SUPER_ADMIN,
        email=super_email,
        password=platform_pw,
        full_name="Root Super Admin",
    )
    _platform_login(client, super_email, platform_pw)

    owner_a_email = f"owner-a.{suffix}@example.com"
    owner_a_pw = "OwnerAPass!2026"
    org_a = client.post(
        "/api/v1/platform/organizations",
        json={
            "name": f"Alpha Invites {suffix}",
            "initial_owner": {
                "full_name": "Alpha Owner",
                "email": owner_a_email,
                "password": owner_a_pw,
            },
        },
    ).json()

    owner_b_email = f"owner-b.{suffix}@example.com"
    owner_b_pw = "OwnerBPass!2026"
    org_b = client.post(
        "/api/v1/platform/organizations",
        json={
            "name": f"Beta Invites {suffix}",
            "initial_owner": {
                "full_name": "Beta Owner",
                "email": owner_b_email,
                "password": owner_b_pw,
            },
        },
    ).json()

    # Add an existing user (belongs to Org B only, platform_role = NONE).
    existing_email = f"existing.{suffix}@example.com"
    existing_pw = "ExistingPass!2026"
    existing_member = client.post(
        f"/api/v1/platform/organizations/{org_b['id']}/members",
        json={
            "full_name": "Existing Beta User",
            "email": existing_email,
            "password": existing_pw,
            "role": "MEMBER",
        },
    ).json()

    # Add an org ADMIN and MEMBER to Org A.
    admin_a_email = f"admin-a.{suffix}@example.com"
    admin_a_pw = "AdminAPass!2026"
    assert (
        client.post(
            f"/api/v1/platform/organizations/{org_a['id']}/members",
            json={
                "full_name": "Alpha Admin",
                "email": admin_a_email,
                "password": admin_a_pw,
                "role": "ADMIN",
            },
        ).status_code
        == 201
    )
    member_a_email = f"member-a.{suffix}@example.com"
    member_a_pw = "MemberAPass!2026"
    assert (
        client.post(
            f"/api/v1/platform/organizations/{org_a['id']}/members",
            json={
                "full_name": "Alpha Member",
                "email": member_a_email,
                "password": member_a_pw,
                "role": "MEMBER",
            },
        ).status_code
        == 201
    )

    # Log in as Org A OWNER and invite a brand-new user.
    sent_emails: list[EmailMessage] = []
    client.cookies.clear()
    _org_login(client, owner_a_email, owner_a_pw, org_a["slug"])

    new_user_email = f"newhire.{suffix}@example.com"
    with patch(
        "app.api.org.send_email_in_background",
        side_effect=sent_emails.append,
    ):
        invite_resp = client.post(
            "/api/v1/org/invitations",
            json={"email": new_user_email.upper(), "role": "MEMBER"},
        )
    assert invite_resp.status_code == 201
    inv_data = invite_resp.json()
    assert inv_data["email"] == new_user_email
    assert inv_data["role"] == "MEMBER"
    assert inv_data["status"] == "PENDING"
    assert "invitation_token_hash" not in inv_data
    assert "token" not in inv_data
    assert len(sent_emails) == 1

    raw_token = _extract_token(sent_emails[-1])
    assert sent_emails[-1].to_email == new_user_email
    assert "as Employee." in sent_emails[-1].text_body
    assert "https://app.knowledgepilot.example.com/invite/" in sent_emails[-1].text_body

    # Stored row contains ONLY the hash, never plaintext token.
    stored = db_session.get(OrganizationInvitation, uuid.UUID(inv_data["id"]))
    assert stored is not None
    assert stored.invitation_token_hash != raw_token
    assert stored.invitation_token_hash == hash_invitation_token(raw_token)

    # Duplicate pending invitation rejected with 409.
    dup_resp = client.post(
        "/api/v1/org/invitations",
        json={"email": new_user_email, "role": "ADMIN"},
    )
    assert dup_resp.status_code == 409

    # Inviting an existing active member rejected with 409.
    active_member_invite = client.post(
        "/api/v1/org/invitations",
        json={"email": member_a_email, "role": "MEMBER"},
    )
    assert active_member_invite.status_code == 409

    # Platform admin can view Org A invitations.
    client.cookies.clear()
    _platform_login(client, super_email, platform_pw)
    plat_list = client.get(
        f"/api/v1/platform/organizations/{org_a['id']}/invitations"
    )
    assert plat_list.status_code == 200
    assert plat_list.json()["total"] == 1
    assert "invitation_token_hash" not in plat_list.json()["items"][0]

    # Public preview rejects invalid token (404).
    client.cookies.clear()
    assert client.get("/api/v1/invitations/invalid-token-value-12345").status_code == 404

    # Public preview succeeds for new user (requires_account_setup = True).
    preview = client.get(f"/api/v1/invitations/{raw_token}")
    assert preview.status_code == 200
    assert preview.json()["requires_account_setup"] is True
    assert preview.json()["email"] == new_user_email
    assert preview.json()["organization_slug"] == org_a["slug"]

    # New user cannot accept without full_name/password or weak password.
    assert (
        client.post(
            "/api/v1/invitations/accept",
            json={"token": raw_token},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/invitations/accept",
            json={
                "token": raw_token,
                "full_name": "New Hire",
                "password": "weakpassword",
            },
        ).status_code
        == 422
    )

    # New user accepts invitation -> creates unified User + active membership.
    new_pw = "StrongNewHire!2026"
    accept_resp = client.post(
        "/api/v1/invitations/accept",
        json={
            "token": raw_token,
            "full_name": "New Hire",
            "password": new_pw,
        },
    )
    assert accept_resp.status_code == 200
    accepted = accept_resp.json()
    assert accepted["created_new_account"] is True
    assert accepted["user"]["email"] == new_user_email
    assert accepted["user"]["platform_role"] == "NONE"
    assert accepted["user"]["is_verified"] is True
    assert accepted["membership"]["role"] == "MEMBER"
    assert accepted["membership"]["is_active"] is True

    # Newly onboarded user can sign in immediately.
    _org_login(client, new_user_email, new_pw, org_a["slug"])

    # Replay attack prevented (re-accepting same token returns 409).
    client.cookies.clear()
    replay_resp = client.post(
        "/api/v1/invitations/accept",
        json={"token": raw_token, "full_name": "Attacker", "password": new_pw},
    )
    assert replay_resp.status_code == 409

    # Existing user flow: Org A ADMIN invites existing Beta user as ADMIN.
    _org_login(client, admin_a_email, admin_a_pw, org_a["slug"])
    # Org ADMIN cannot invite with OWNER role (403).
    assert (
        client.post(
            "/api/v1/org/invitations",
            json={"email": f"blocked-owner.{suffix}@example.com", "role": "OWNER"},
        ).status_code
        == 403
    )

    with patch(
        "app.api.org.send_email_in_background",
        side_effect=sent_emails.append,
    ):
        exist_inv_resp = client.post(
            "/api/v1/org/invitations",
            json={"email": existing_email, "role": "ADMIN"},
        )
    assert exist_inv_resp.status_code == 201
    assert "as Manager." in sent_emails[-1].text_body
    exist_token = _extract_token(sent_emails[-1])

    # Existing user preview shows requires_account_setup = False.
    client.cookies.clear()
    exist_preview = client.get(f"/api/v1/invitations/{exist_token}")
    assert exist_preview.status_code == 200
    assert exist_preview.json()["requires_account_setup"] is False

    # Existing user accepts without providing password -> reuses existing User record.
    exist_accept = client.post(
        "/api/v1/invitations/accept",
        json={"token": exist_token},
    )
    assert exist_accept.status_code == 200
    assert exist_accept.json()["created_new_account"] is False
    assert exist_accept.json()["user"]["id"] == existing_member["user_id"]
    assert exist_accept.json()["membership"]["role"] == "ADMIN"

    # Exactly 1 User row exists for existing_email and password was preserved.
    assert (
        db_session.scalar(select(func.count(User.id)).where(User.email == existing_email))
        == 1
    )
    reloaded = db_session.get(User, uuid.UUID(existing_member["user_id"]))
    assert reloaded is not None
    assert verify_password(existing_pw, reloaded.password_hash) is True

    # MEMBER cannot invite, list, resend, or revoke invitations (403).
    client.cookies.clear()
    _org_login(client, member_a_email, member_a_pw, org_a["slug"])
    assert (
        client.post(
            "/api/v1/org/invitations",
            json={"email": f"denied.{suffix}@example.com", "role": "MEMBER"},
        ).status_code
        == 403
    )
    assert client.get("/api/v1/org/invitations").status_code == 403

    for action in ("resend", "revoke"):
        url = f"/api/v1/org/invitations/{inv_data['id']}/{action}"
        assert client.post(url).status_code == 403

    # An Employee cannot change or remove another member in the same organization.
    target = f"/api/v1/org/members/{exist_accept.json()['membership']['id']}"
    assert client.patch(target, json={"role": "MEMBER"}).status_code == 403
    assert client.delete(target).status_code == 403

    # Expired invitation flow + resend rotation.
    client.cookies.clear()
    _org_login(client, owner_a_email, owner_a_pw, org_a["slug"])
    expiring_email = f"expire.{suffix}@example.com"
    with patch(
        "app.api.org.send_email_in_background",
        side_effect=sent_emails.append,
    ):
        exp_inv_resp = client.post(
            "/api/v1/org/invitations",
            json={"email": expiring_email, "role": "MEMBER"},
        )
    assert exp_inv_resp.status_code == 201
    exp_inv_id = exp_inv_resp.json()["id"]
    old_token = _extract_token(sent_emails[-1])

    # Force expiration in DB.
    exp_row = db_session.get(OrganizationInvitation, uuid.UUID(exp_inv_id))
    assert exp_row is not None
    exp_row.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
    db_session.commit()

    # Expired invitation cannot be accepted (410 Gone).
    client.cookies.clear()
    assert (
        client.post(
            "/api/v1/invitations/accept",
            json={
                "token": old_token,
                "full_name": "Late User",
                "password": "StrongLatePassword!2026",
            },
        ).status_code
        == 410
    )

    # Tenant isolation: Org B cannot list, resend, or revoke Org A's invitation.
    _org_login(client, owner_b_email, owner_b_pw, org_b["slug"])
    assert client.get("/api/v1/org/invitations").json()["total"] == 0
    assert (
        client.post(f"/api/v1/org/invitations/{exp_inv_id}/resend").status_code == 404
    )
    assert (
        client.post(f"/api/v1/org/invitations/{exp_inv_id}/revoke").status_code == 404
    )

    # Org A OWNER resends -> rotates token, restores PENDING, invalidates old token.
    client.cookies.clear()
    _org_login(client, owner_a_email, owner_a_pw, org_a["slug"])
    with patch(
        "app.api.org.send_email_in_background",
        side_effect=sent_emails.append,
    ):
        resend_resp = client.post(f"/api/v1/org/invitations/{exp_inv_id}/resend")
    assert resend_resp.status_code == 200
    assert resend_resp.json()["status"] == "PENDING"
    new_token = _extract_token(sent_emails[-1])
    assert new_token != old_token
    assert client.get(f"/api/v1/invitations/{old_token}").status_code == 404

    # Revoke invitation -> cannot be accepted (410) or resent (409).
    revoke_resp = client.post(f"/api/v1/org/invitations/{exp_inv_id}/revoke")
    assert revoke_resp.status_code == 200
    assert revoke_resp.json()["status"] == "REVOKED"
    assert (
        client.post(f"/api/v1/org/invitations/{exp_inv_id}/resend").status_code == 409
    )
    client.cookies.clear()
    assert (
        client.post(
            "/api/v1/invitations/accept",
            json={
                "token": new_token,
                "full_name": "Revoked User",
                "password": "StrongRevokedPassword!2026",
            },
        ).status_code
        == 410
    )

    # Org A can disable member invitations via organization_settings.
    _org_login(client, owner_a_email, owner_a_pw, org_a["slug"])
    assert (
        client.patch(
            "/api/v1/org/settings",
            json={"allow_member_invites": False},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/org/invitations",
            json={"email": f"blocked-setting.{suffix}@example.com", "role": "MEMBER"},
        ).status_code
        == 403
    )
