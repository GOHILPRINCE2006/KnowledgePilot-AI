import logging
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import (
    generate_invitation_token, hash_invitation_token, hash_password, verify_invitation_token,
)
from app.db.session import get_session_factory
from app.models.application import (
    ApplicationStatus, EmailStatus, OrganizationApplication, OwnerActivationToken,
)
from app.models.organization import (
    Organization, OrganizationMembership, OrganizationRole, OrganizationStatus, normalize_slug,
)
from app.models.organization_settings import OrganizationSettings
from app.models.user import PlatformRole, User
from app.schemas.application import ApplicationCreate, ReviewRequest
from app.services.email import EmailMessage, get_email_sender, render_owner_activation_email
from app.services.invitation import PasswordPolicyError, validate_new_user_password_policy
from app.services.organization import create_organization, get_organization_by_slug

logger = logging.getLogger(__name__)
Delivery = tuple[uuid.UUID, EmailMessage]


class ApplicationNotFound(Exception):
    pass


class ApplicationConflict(Exception):
    pass


class ActivationDenied(Exception):
    pass


class InvalidActivation(Exception):
    pass


def submit_application(db: Session, payload: ApplicationCreate) -> OrganizationApplication:
    application = OrganizationApplication(**payload.model_dump(), status=ApplicationStatus.PENDING)
    db.add(application)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if getattr(exc.orig, "sqlstate", None) != "23505":
            raise
        raise ApplicationConflict("A matching application is already pending.") from None
    return application


def list_applications(
    db: Session, status: ApplicationStatus | None, limit: int, offset: int
) -> tuple[list[OrganizationApplication], int]:
    query = select(OrganizationApplication)
    if status is not None:
        query = query.where(OrganizationApplication.status == status)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.scalars(query.order_by(
        OrganizationApplication.created_at.desc(), OrganizationApplication.id
    ).limit(limit).offset(offset))
    return list(rows), int(total or 0)


def get_application(
    db: Session, application_id: uuid.UUID, *, lock: bool = False
) -> OrganizationApplication:
    query = select(OrganizationApplication).where(OrganizationApplication.id == application_id)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    application = db.scalar(query)
    if application is None:
        raise ApplicationNotFound("Application not found.")
    return application


def current_activation(db: Session, application_id: uuid.UUID) -> OwnerActivationToken | None:
    return db.scalar(select(OwnerActivationToken).where(
        OwnerActivationToken.application_id == application_id,
        OwnerActivationToken.revoked_at.is_(None),
    ).order_by(OwnerActivationToken.created_at.desc()).limit(1))


def _issue_token(
    db: Session, application: OrganizationApplication, user_id: uuid.UUID, requires_password: bool
) -> Delivery:
    raw, digest = generate_invitation_token()
    token = OwnerActivationToken(
        application_id=application.id, organization_id=application.provisioned_organization_id,
        user_id=user_id, token_hash=digest, requires_password_setup=requires_password,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=get_settings().invitation_expire_hours),
    )
    db.add(token)
    db.flush()
    message = render_owner_activation_email(
        email=application.owner_email, organization=application.company_name,
        token=raw, expires_at=token.expires_at, requires_password=requires_password,
    )
    return token.id, message


def _provision(db: Session, application: OrganizationApplication, reviewer: User) -> Delivery:
    user = db.scalar(select(User).where(User.email == application.owner_email).with_for_update())
    if user is not None and not user.is_active:
        raise ApplicationConflict("The owner account is inactive. Resolve the account status before approval.")

    slug = normalize_slug(application.company_name)[:100].rstrip("-")
    if len(slug) < 2 or get_organization_by_slug(db, slug):
        slug = f"{slug[:87].rstrip('-') or 'org'}-{application.id.hex[:12]}"
    organization, _ = create_organization(
        db, name=application.company_name, slug=slug, description=application.company_description,
        contact_email=application.business_email, created_by_id=reviewer.id, commit=False,
    )
    settings = organization.settings
    if settings is None:
        raise ApplicationConflict("Default organization settings were not provisioned.")
    settings.website = application.website
    settings.address = application.business_address
    # The legacy application accepts country names; settings accept only two-letter codes.
    country = application.country or ""
    if len(country) == 2 and country.isascii() and country.isalpha():
        settings.country = country.upper()

    requires_password = user is None
    if user is None:
        user = User(
            email=application.owner_email, full_name=application.owner_full_name,
            password_hash=hash_password(secrets.token_urlsafe(48)),
            platform_role=PlatformRole.NONE, is_active=False, is_verified=False,
            must_change_password=True,
        )
        db.add(user)
        db.flush()

    db.add(OrganizationMembership(
        organization_id=organization.id, user_id=user.id, role=OrganizationRole.OWNER,
        is_active=False, invited_by=reviewer.id,
    ))
    application.provisioned_organization_id = organization.id
    return _issue_token(db, application, user.id, requires_password)


def review_application(
    db: Session, application_id: uuid.UUID, payload: ReviewRequest, reviewer: User
) -> tuple[OrganizationApplication, Delivery | None]:
    try:
        application = get_application(db, application_id, lock=True)
        if application.status != ApplicationStatus.PENDING:
            raise ApplicationConflict("This application has already been reviewed.")
        application.reviewed_by_id = reviewer.id
        application.reviewer_platform_role = reviewer.platform_role
        application.reviewed_at = datetime.now(timezone.utc)
        application.reviewer_note = payload.reviewer_note or None
        delivery = None
        if payload.decision == "APPROVE":
            application.status = ApplicationStatus.APPROVED
            delivery = _provision(db, application, reviewer)
        else:
            application.status = ApplicationStatus.REJECTED
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ApplicationConflict("Conflicting provisioning data. Refresh and try again.") from None
    except Exception:
        db.rollback()
        raise
    return application, delivery


def _pending_owner(
    db: Session, application: OrganizationApplication, token: OwnerActivationToken
) -> tuple[User, OrganizationMembership]:
    if (application.status != ApplicationStatus.APPROVED
            or application.provisioned_organization_id != token.organization_id
            or token.requires_password_setup is None):
        raise ApplicationConflict("No eligible pending activation.")
    user = db.get(User, token.user_id, with_for_update=True, populate_existing=True)
    org = db.get(Organization, token.organization_id, with_for_update=True)
    membership = db.scalar(select(OrganizationMembership).where(
        OrganizationMembership.organization_id == token.organization_id,
        OrganizationMembership.user_id == token.user_id,
    ).with_for_update().execution_options(populate_existing=True))
    if not membership or membership.is_active or membership.role != OrganizationRole.OWNER:
        raise ApplicationConflict("No pending owner membership.")
    if not org or org.status != OrganizationStatus.ACTIVE or not user or user.email != application.owner_email:
        raise ActivationDenied("This workspace cannot be activated.")
    if token.requires_password_setup:
        if user.is_active or user.is_verified or not user.must_change_password or user.platform_role != PlatformRole.NONE:
            raise ActivationDenied("Account is no longer eligible for password setup.")
    elif not user.is_active:
        raise ActivationDenied("Account is deactivated.")
    return user, membership


def resend_activation(db: Session, application_id: uuid.UUID) -> Delivery:
    try:
        # Both resend and activation lock application first, then token, then owner.
        application = get_application(db, application_id, lock=True)
        old = db.scalar(select(OwnerActivationToken).where(
            OwnerActivationToken.application_id == application.id,
            OwnerActivationToken.used_at.is_(None), OwnerActivationToken.revoked_at.is_(None),
        ).with_for_update().execution_options(populate_existing=True))
        if old is None or old.requires_password_setup is None:
            raise ApplicationConflict("No pending owner activation.")
        _pending_owner(db, application, old)
        old.revoked_at = datetime.now(timezone.utc)
        db.flush()  # Release the partial unique index slot before inserting the replacement.
        delivery = _issue_token(db, application, old.user_id, old.requires_password_setup)
        db.commit()
        return delivery
    except Exception:
        db.rollback()
        raise


def activate_owner(db: Session, raw: str, password: str | None) -> None:
    digest = hash_invitation_token(raw)
    try:
        application_id = db.scalar(select(OwnerActivationToken.application_id).where(
            OwnerActivationToken.token_hash == digest
        ))
        if not application_id:
            raise InvalidActivation
        application = get_application(db, application_id, lock=True)
        token = db.scalar(select(OwnerActivationToken).where(
            OwnerActivationToken.application_id == application_id,
            OwnerActivationToken.token_hash == digest,
        ).with_for_update().execution_options(populate_existing=True))
        if (not token or not verify_invitation_token(raw, token.token_hash)
                or token.revoked_at or token.used_at or token.expires_at <= datetime.now(timezone.utc)):
            raise InvalidActivation
        user, membership = _pending_owner(db, application, token)
        if token.requires_password_setup:
            if not password:
                raise PasswordPolicyError("Set a password to activate your account.")
            settings = db.get(OrganizationSettings, token.organization_id)
            if not settings:
                raise ApplicationConflict("Organization settings unavailable.")
            validate_new_user_password_policy(password, settings)
            user.password_hash = hash_password(password)
            user.is_active = True
            user.is_verified = True
            user.must_change_password = False
        membership.is_active = True
        token.used_at = datetime.now(timezone.utc)
        db.commit()
    except Exception:
        db.rollback()
        raise


def deliver_activation(token_id: uuid.UUID, message: EmailMessage) -> None:
    """Post-commit background task. Never persist SMTP exception text or message bodies."""
    settings = get_settings()
    failure = None
    try:
        get_email_sender(settings).send(message)
        if settings.email_provider == "log":
            failure = "Delivery skipped by the log provider."
    except Exception:
        failure = "Email delivery failed. Check the sender configuration and retry."

    try:
        with get_session_factory().begin() as db:
            db.execute(update(OwnerActivationToken).where(
                OwnerActivationToken.id == token_id
            ).values(
                email_status=EmailStatus.FAILED if failure else EmailStatus.SENT,
                email_sent_at=None if failure else datetime.now(timezone.utc),
                email_error=failure,
            ))
    except SQLAlchemyError:
        logger.error("Could not record activation email delivery status.")
