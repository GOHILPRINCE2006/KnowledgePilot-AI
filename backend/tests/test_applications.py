"""Real commits and competing connections require a dedicated disposable PostgreSQL DB.

Set KP_TEST_DATABASE_URL to a migrated loopback database named kp_test_*.
Never fall back to the application's DATABASE_URL. All email traffic is mocked.
"""
import os
import re
import secrets
import smtplib
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.core.security import (
    create_access_token, create_org_access_token, hash_invitation_token, hash_password, verify_password,
)
from app.db.session import get_db
from app.main import app
from app.models import (
    Organization, OrganizationApplication, OrganizationMembership, OrganizationRole,
    OrganizationSettings, OwnerActivationToken, PlatformRole, User,
)
from app.services import application as service

PUBLIC = "/api/v1/organization-applications"
ADMIN = "/api/v1/platform/organization-applications"
ACTIVATE = "/api/v1/owner-activations/activate"


@pytest.fixture
def sessions(monkeypatch):
    raw = os.getenv("KP_TEST_DATABASE_URL")
    if not raw:
        pytest.skip("Dedicated KP_TEST_DATABASE_URL not set")
    url = make_url(raw)
    if (url.host not in ("127.0.0.1", "::1") or url.query
            or not (url.database or "").startswith("kp_test_") or url.get_backend_name() != "postgresql"):
        pytest.fail("Expected a dedicated loopback kp_test_* PostgreSQL database")
    engine = create_engine(url, hide_parameters=True)
    factory = sessionmaker(engine, expire_on_commit=False, autoflush=False)

    def test_db():
        with factory() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, test_db)
    monkeypatch.setattr(service, "get_session_factory", lambda: factory)
    monkeypatch.setenv("JWT_SECRET_KEY", secrets.token_urlsafe(48))
    monkeypatch.setenv("EMAIL_PROVIDER", "smtp")
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USERNAME", "sender@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", secrets.token_urlsafe(24))
    monkeypatch.setenv("SMTP_FROM_EMAIL", "sender@example.com")
    monkeypatch.setenv("SMTP_USE_TLS", "true")
    monkeypatch.setenv("SMTP_USE_SSL", "false")
    monkeypatch.setenv("FRONTEND_BASE_URL", "https://example.com")
    get_settings.cache_clear()
    try:
        yield factory
    finally:
        get_settings.cache_clear()
        engine.dispose()


@pytest.fixture(autouse=True)
def mail(monkeypatch):
    smtp = MagicMock()
    monkeypatch.setattr(smtplib, "SMTP", smtp)
    monkeypatch.setattr(smtplib, "SMTP_SSL", MagicMock(side_effect=AssertionError))
    return smtp.return_value.__enter__.return_value


@pytest.fixture
def client(sessions):
    with TestClient(app) as browser:
        yield browser


@pytest.fixture
def company():
    key = uuid.uuid4().hex
    return dict(company_name=f"Example {key}", business_email=f"INFO-{key}@example.com",
                owner_full_name=" Example Owner ", owner_email=f"OWNER-{key}@example.com")


def account(sessions, role=PlatformRole.ADMIN, *, email=None, active=True):
    user = User(full_name="Test User", email=email or f"{uuid.uuid4()}@example.com",
                password_hash=hash_password(secrets.token_urlsafe(32)), platform_role=role,
                is_active=active, is_verified=True)
    with sessions() as db:
        db.add(user)
        db.commit()
    return user


def authenticate(client, user):
    client.cookies.set(get_settings().auth_cookie_name,
                       create_access_token(subject=str(user.id), role=user.platform_role))


def submit(client, company):
    result = client.post(PUBLIC, json=company)
    assert result.status_code == 201
    assert set(result.json()) == {"id", "status", "message"}
    assert result.json()["status"] == "PENDING"
    return ADMIN + "/" + result.json()["id"]


def decide(client, path, action="APPROVE"):
    return client.patch(path + "/decision", json={"decision": action, "reviewer_note": " Reviewed "})


def token_from(mail):
    message = mail.send_message.call_args.args[0]
    return re.search(r"#token=([A-Za-z0-9_-]+)", message.get_body(("plain",)).get_content())[1]


def test_public_submission_and_duplicate_prevention(client, company, sessions):
    path = submit(client, company)
    with sessions() as db:
        row = db.get(OrganizationApplication, uuid.UUID(path.split("/")[-1]))
        assert row.owner_email == company["owner_email"].lower()
        assert row.business_email == company["business_email"].lower()
        assert row.owner_full_name == "Example Owner"
        assert row.provisioned_organization_id is None and row.reviewed_by_id is None
        assert db.scalar(select(User).where(User.email == row.owner_email)) is None
        assert db.scalar(select(Organization).where(Organization.name == row.company_name)) is None
    for field in ("business_email", "owner_email"):
        other = dict(company, **{field: f"{uuid.uuid4()}@example.com"})
        assert client.post(PUBLIC, json=other).status_code == 409


@pytest.mark.parametrize("bad", [
    {"company_name": " "}, {"owner_full_name": "x"}, {"owner_email": "bad"},
    {"business_email": "bad"}, {"website": "javascript:bad"}, {"owner_phone": "abc"},
    {"password": "not-accepted"}, {"platform_role": "ADMIN"}, {"status": "APPROVED"},
])
def test_validation(client, company, bad):
    result = client.post(PUBLIC, json=company | bad)
    assert result.status_code == 422
    assert "not-accepted" not in result.text


def test_validation_redacts_secrets(client):
    token = secrets.token_hex(6)
    password = secrets.token_hex(80)
    response = client.post(ACTIVATE, json={"token": token, "password": password})
    assert response.status_code == 422
    assert token not in response.text and password not in response.text


def test_management_permissions(client, sessions, company):
    path = submit(client, company)
    for role in [None, *OrganizationRole]:
        if role:
            client.cookies.set(get_settings().org_auth_cookie_name, create_org_access_token(
                subject=str(uuid.uuid4()), organization_id=str(uuid.uuid4()), role=role,
            ))
        assert client.get(ADMIN).status_code == 401
        assert client.get(path).status_code == 401
        assert decide(client, path).status_code == 401
        assert client.post(path + "/activation-email/resend").status_code == 401
    authenticate(client, account(sessions, PlatformRole.NONE))
    assert client.get(ADMIN).status_code == 403
    assert client.get(path).status_code == 403
    assert decide(client, path).status_code == 403
    assert client.post(path + "/activation-email/resend").status_code == 403


@pytest.mark.parametrize("role", [PlatformRole.ADMIN, PlatformRole.SUPER_ADMIN])
def test_review_and_new_owner(client, sessions, company, mail, role):
    company.update(website="https://example.com", country="in", business_address="Business address",
                   company_description="Company description", owner_phone="+91 1234567890")
    path = submit(client, company)
    reviewer = account(sessions, role)
    authenticate(client, reviewer)
    assert client.post(path + "/activation-email/resend").status_code == 409
    assert client.patch(path + "/decision", json={"decision": "INVALID"}).status_code == 422
    assert client.get(ADMIN, params={"status": "PENDING"}).status_code == 200
    assert client.get(path).json()["decision"] is None

    # A separate transaction must already see both the review and the token at send time.
    observed = []
    def check_committed(message):
        with sessions() as db:
            row = db.get(OrganizationApplication, uuid.UUID(path.split("/")[-1]))
            observed.append((row.status, service.current_activation(db, row.id) is not None))

    mail.send_message.side_effect = check_committed
    result = decide(client, path)
    assert result.status_code == 200
    assert observed == [("APPROVED", True)]
    mail.starttls.assert_called_once()
    mail.login.assert_called_once()
    raw = token_from(mail)
    assert raw not in result.text
    org_id = uuid.UUID(result.json()["provisioned_organization_id"])
    with sessions() as db:
        org = db.get(Organization, org_id)
        assert org.name == company["company_name"] and org.created_by_id == reviewer.id
        assert org.description == company["company_description"]
        settings = db.get(OrganizationSettings, org_id)
        assert settings.country == "IN" and settings.website == "https://example.com/"
        owner = db.scalar(select(OrganizationMembership).where(OrganizationMembership.organization_id == org_id))
        assert owner.role == OrganizationRole.OWNER and not owner.is_active
        assert owner.user.platform_role == PlatformRole.NONE and not owner.user.is_active
        activation = db.scalar(select(OwnerActivationToken).where(OwnerActivationToken.organization_id == org_id))
        assert activation.token_hash == hash_invitation_token(raw) and activation.token_hash != raw
        assert activation.email_status == "SENT" and activation.email_sent_at
    other = PlatformRole.ADMIN if role == PlatformRole.SUPER_ADMIN else PlatformRole.SUPER_ADMIN
    authenticate(client, account(sessions, other))
    detail = client.get(path)
    assert detail.json()["reviewed_by_id"] == str(reviewer.id)
    assert detail.json()["reviewer_platform_role"] == role and detail.json()["reviewed_at"]
    assert detail.json()["reviewer_note"] == "Reviewed" and detail.json()["decision"] == "APPROVE"
    assert detail.json()["email_status"] == "SENT"
    assert raw not in detail.text and "token_hash" not in detail.text
    assert all(item["status"] == "APPROVED" for item in client.get(ADMIN + "?status=APPROVED").json()["items"])
    for action in ("APPROVE", "REJECT"):
        assert decide(client, path, action).status_code == 409
    assert mail.send_message.call_count == 1
    assert client.post(ACTIVATE, json={"token": raw}).status_code == 422
    assert client.post(ACTIVATE, json={"token": raw, "password": "weak"}).status_code == 422
    password = secrets.token_urlsafe(24) + "Aa1!"
    payload = {"token": raw, "password": password}
    assert client.post(ACTIVATE, json=payload).status_code == 200
    assert client.post(ACTIVATE, json=payload).status_code == 410
    assert client.post(path + "/activation-email/resend").status_code == 409
    assert client.get(path).json()["activated_at"]
    with sessions() as db:
        member = db.get(OrganizationMembership, owner.id)
        assert member.is_active and member.user.is_active and member.user.is_verified
        assert verify_password(password, member.user.password_hash)


def test_rejection(client, company, sessions, mail):
    path = submit(client, company)
    authenticate(client, account(sessions))
    assert decide(client, path, "REJECT").json()["status"] == "REJECTED"
    assert decide(client, path).status_code == 409
    assert client.post(path + "/activation-email/resend").status_code == 409
    with sessions() as db:
        assert db.scalar(select(Organization).where(Organization.name == company["company_name"])) is None
        assert db.scalar(select(User).where(User.email == company["owner_email"].lower())) is None
    mail.send_message.assert_not_called()


def test_existing_identity_preserves_password_and_role(client, sessions, company, mail):
    user = account(sessions, PlatformRole.ADMIN, email=company["owner_email"])
    path = submit(client, company)
    authenticate(client, account(sessions))
    assert decide(client, path).status_code == 200
    payload = {"token": token_from(mail), "password": secrets.token_urlsafe(32)}
    assert client.post(ACTIVATE, json=payload).status_code == 200
    with sessions() as db:
        original = db.get(User, user.id)
        assert original.password_hash == user.password_hash and original.platform_role == PlatformRole.ADMIN
        assert len(original.memberships) == 1 and original.memberships[0].is_active


def test_deactivated_account(client, sessions, company, mail):
    user = account(sessions, PlatformRole.NONE, email=company["owner_email"], active=False)
    path = submit(client, company)
    authenticate(client, account(sessions))
    assert decide(client, path).status_code == 409
    assert client.get(path).json()["status"] == "PENDING"
    mail.send_message.assert_not_called()
    with sessions.begin() as db:
        db.get(User, user.id).is_active = True
    assert decide(client, path).status_code == 200
    with sessions.begin() as db:
        db.get(User, user.id).is_active = False
    assert client.post(ACTIVATE, json={"token": token_from(mail)}).status_code == 403
    assert client.post(path + "/activation-email/resend").status_code == 403
    with sessions() as db:
        assert not db.get(User, user.id).is_active


@pytest.mark.parametrize("failure", ["connect", "login", "send"])
def test_delivery_failure_resend_and_expiration(client, sessions, company, mail, failure, caplog):
    path = submit(client, company)
    authenticate(client, account(sessions))
    target = {"login": mail.login, "connect": mail.ehlo, "send": mail.send_message}[failure]
    target.side_effect = (smtplib.SMTPAuthenticationError(535, b"private-detail") if failure == "login"
                          else OSError("private-detail"))
    assert decide(client, path).status_code == 200
    detail = client.get(path).json()
    assert detail["status"] == "APPROVED" and detail["email_status"] == "FAILED"
    assert "private-detail" not in caplog.text
    app_id = uuid.UUID(detail["id"])
    with sessions() as db:
        old = service.current_activation(db, app_id)
        assert old.email_error and "private-detail" not in old.email_error
    target.side_effect = None
    retry = path + "/activation-email/resend"
    assert client.post(retry).status_code == 202
    first = token_from(mail)
    assert client.post(retry).status_code == 202
    second = token_from(mail)
    assert first != second and first not in caplog.text and second not in caplog.text
    assert client.post(ACTIVATE, json={"token": first}).status_code == 410
    with sessions.begin() as db:
        assert db.get(OwnerActivationToken, old.id).revoked_at
        service.current_activation(db, app_id).expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    assert client.post(ACTIVATE, json={"token": second}).status_code == 410
    assert client.post(retry).status_code == 202
    assert client.get(path).json()["email_status"] == "SENT"


def test_provisioning_rollback(client, sessions, company, mail, monkeypatch):
    path = submit(client, company)
    authenticate(client, account(sessions))
    monkeypatch.setattr(service, "_issue_token", MagicMock(side_effect=RuntimeError("test failure")))
    with pytest.raises(RuntimeError, match="test failure"):
        decide(client, path)
    assert client.get(path).json()["status"] == "PENDING"
    with sessions() as db:
        assert db.scalar(select(Organization).where(Organization.name == company["company_name"])) is None
        assert db.scalar(select(User).where(User.email == company["owner_email"].lower())) is None
    mail.send_message.assert_not_called()


def test_disabled_delivery_does_not_claim_success(client, sessions, company, mail, monkeypatch, caplog):
    monkeypatch.setenv("EMAIL_PROVIDER", "log")
    get_settings.cache_clear()
    path = submit(client, company)
    authenticate(client, account(sessions))
    with caplog.at_level("INFO", logger="app.services.email"):
        assert decide(client, path).status_code == 200
    assert "delivery skipped" in caplog.text
    assert "#token=" not in caplog.text
    mail.send_message.assert_not_called()
    detail = client.get(path).json()
    assert detail["email_status"] == "FAILED" and detail["email_sent_at"] is None


def test_unknown_token_and_legacy_activation_fail_closed(client, sessions, company, mail):
    path = submit(client, company)
    authenticate(client, account(sessions))
    assert decide(client, path).status_code == 200
    assert client.post(ACTIVATE, json={"token": secrets.token_urlsafe(32)}).status_code == 410
    with sessions.begin() as db:
        activation = service.current_activation(db, uuid.UUID(path.split("/")[-1]))
        activation.requires_password_setup = None
    payload = {"token": token_from(mail), "password": secrets.token_urlsafe(24) + "Aa1!"}
    assert client.post(ACTIVATE, json=payload).status_code == 409
    assert client.post(path + "/activation-email/resend").status_code == 409
    with sessions() as db:
        assert not db.get(User, activation.user_id).is_active
        assert db.get(OwnerActivationToken, activation.id).used_at is None


def test_concurrent_activation(client, sessions, company, mail):
    path = submit(client, company)
    authenticate(client, account(sessions))
    assert decide(client, path).status_code == 200
    raw = token_from(mail)
    barrier = Barrier(2, timeout=10)

    @event.listens_for(sessions.kw["bind"], "before_cursor_execute")
    def synchronize(conn, cursor, statement, parameters, context, executemany):
        if "FROM organization_applications" in statement and "FOR UPDATE" in statement:
            barrier.wait()

    def activate(password):
        with TestClient(app) as browser:
            return browser.post(ACTIVATE, json={"token": raw, "password": password}).status_code

    passwords = [secrets.token_urlsafe(24) + "Aa1!" for _ in range(2)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(activate, passwords))
    assert sorted(results) == [200, 410]
    with sessions() as db:
        user = db.scalar(select(User).where(User.email == company["owner_email"].lower()))
        assert verify_password(passwords[results.index(200)], user.password_hash)


@pytest.mark.parametrize("second", ["APPROVE", "REJECT"])
def test_concurrent_decisions(client, sessions, company, mail, second):
    path = submit(client, company)
    reviewers = [account(sessions, role) for role in (PlatformRole.ADMIN, PlatformRole.SUPER_ADMIN)]
    barrier = Barrier(2, timeout=10)

    @event.listens_for(sessions.kw["bind"], "before_cursor_execute")
    def synchronize(conn, cursor, statement, parameters, context, executemany):
        if "FROM organization_applications" in statement and "FOR UPDATE" in statement:
            barrier.wait()

    def review(user, action):
        with TestClient(app) as browser:
            authenticate(browser, user)
            return decide(browser, path, action)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(review, reviewers, ["APPROVE", second]))
    assert sorted(result.status_code for result in results) == [200, 409]
    winner = next(result.json() for result in results if result.status_code == 200)
    authenticate(client, reviewers[0])
    assert client.get(path).json()["reviewed_by_id"] == winner["reviewed_by_id"]
    with sessions() as db:
        count = db.scalar(select(func.count(Organization.id)).where(Organization.name == company["company_name"]))
        assert count == mail.send_message.call_count == int(winner["status"] == "APPROVED")
