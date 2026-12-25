import html
import logging
import smtplib
import ssl
from dataclasses import dataclass
from datetime import datetime, timezone
from email.message import EmailMessage as MimeEmailMessage
from email.utils import formataddr
from typing import Protocol
from urllib.parse import quote

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EmailMessage:
    """Provider-agnostic outbound email payload."""

    to_email: str
    subject: str
    text_body: str
    html_body: str


class EmailDeliveryError(Exception):
    """Raised when an email provider cannot deliver an outbound message."""


class EmailSender(Protocol):
    """Abstraction allowing SMTP, SendGrid, Resend, or mock senders to be swapped."""

    def send(self, message: EmailMessage) -> None:
        """Deliver an outbound email message."""


class SMTPEmailSender:
    """SMTP-backed email sender configured via environment settings."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def send(self, message: EmailMessage) -> None:
        if not self._settings.smtp_host:
            raise EmailDeliveryError(
                "SMTP_HOST is not configured. Set SMTP settings in backend/.env."
            )

        mime = MimeEmailMessage()
        mime["Subject"] = message.subject
        mime["From"] = formataddr(
            (self._settings.smtp_from_name, self._settings.smtp_from_email)
        )
        mime["To"] = message.to_email
        mime.set_content(message.text_body)
        mime.add_alternative(message.html_body, subtype="html")

        try:
            if self._settings.smtp_use_ssl:
                with smtplib.SMTP_SSL(
                    self._settings.smtp_host,
                    self._settings.smtp_port,
                    timeout=15,
                    context=ssl.create_default_context(),
                ) as server:
                    self._authenticate_and_send(server, mime)
            else:
                with smtplib.SMTP(
                    self._settings.smtp_host,
                    self._settings.smtp_port,
                    timeout=15,
                ) as server:
                    server.ehlo()
                    if self._settings.smtp_use_tls:
                        server.starttls(context=ssl.create_default_context())
                        server.ehlo()
                    self._authenticate_and_send(server, mime)
        except smtplib.SMTPAuthenticationError:
            raise EmailDeliveryError("SMTP authentication failed.") from None
        except (smtplib.SMTPException, OSError):
            raise EmailDeliveryError("SMTP delivery failed.") from None

    def _authenticate_and_send(
        self, server: smtplib.SMTP, mime: MimeEmailMessage
    ) -> None:
        if self._settings.smtp_username and self._settings.smtp_password:
            server.login(self._settings.smtp_username, self._settings.smtp_password)
        server.send_message(mime)


class LogEmailSender:
    """Development email sender that records metadata without leaking tokens."""

    def send(self, message: EmailMessage) -> None:
        logger.info(
            "Email delivery skipped (EMAIL_PROVIDER=log): to=%s subject=%r",
            message.to_email,
            message.subject,
        )


def get_email_sender(settings: Settings | None = None) -> EmailSender:
    """Return the configured email provider implementation."""
    resolved = settings or get_settings()
    if resolved.email_provider == "log":
        return LogEmailSender()
    if resolved.email_provider == "smtp":
        return SMTPEmailSender(resolved)
    raise EmailDeliveryError(
        f"Unsupported EMAIL_PROVIDER '{resolved.email_provider}'."
    )


def build_invitation_url(token: str, settings: Settings | None = None) -> str:
    """Build the frontend invitation acceptance URL for a raw invitation token."""
    resolved = settings or get_settings()
    base_url = resolved.frontend_base_url.rstrip("/")
    return f"{base_url}/invite/{quote(token, safe='')}"


def render_organization_invitation_email(
    *,
    to_email: str,
    organization_name: str,
    inviter_name: str,
    role: str,
    invitation_url: str,
    expires_at: datetime,
) -> EmailMessage:
    """Render plain-text and HTML templates for an organization invitation email."""
    expires_utc = expires_at.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    subject = f"You're invited to join {organization_name} on KnowledgePilot AI"

    text_body = (
        f"Hello,\n\n"
        f"{inviter_name} has invited you to join {organization_name} on "
        f"KnowledgePilot AI as {role}.\n\n"
        f"Accept your invitation using the link below:\n"
        f"{invitation_url}\n\n"
        f"This invitation expires on {expires_utc}.\n"
        f"If you already have a KnowledgePilot AI account, you will simply accept "
        f"to join with your existing credentials. Otherwise, you can set a password "
        f"when accepting.\n\n"
        f"If you did not expect this invitation, you can safely ignore this email.\n"
    )

    safe_org = html.escape(organization_name)
    safe_inviter = html.escape(inviter_name)
    safe_role = html.escape(role)
    safe_url = html.escape(invitation_url, quote=True)
    safe_expires = html.escape(expires_utc)

    html_body = (
        "<!DOCTYPE html>"
        '<html lang="en">'
        '<body style="font-family: Arial, sans-serif; color: #0f172a; line-height: 1.6;">'
        '<div style="max-width: 560px; margin: 0 auto; padding: 24px;">'
        f'<h2 style="margin-top: 0;">Join {safe_org} on KnowledgePilot AI</h2>'
        f"<p><strong>{safe_inviter}</strong> has invited you to join "
        f"<strong>{safe_org}</strong> as <strong>{safe_role}</strong>.</p>"
        '<p style="margin: 24px 0;">'
        f'<a href="{safe_url}" '
        'style="display: inline-block; background-color: #2563eb; color: #ffffff; '
        'padding: 12px 20px; text-decoration: none; border-radius: 6px; font-weight: 600;">'
        "Accept Invitation</a></p>"
        f'<p style="font-size: 13px; color: #475569;">Or copy this link into your browser:<br />'
        f'<a href="{safe_url}">{safe_url}</a></p>'
        f'<p style="font-size: 13px; color: #475569;">This invitation expires on '
        f"<strong>{safe_expires}</strong>.</p>"
        '<p style="font-size: 12px; color: #64748b;">'
        "Existing KnowledgePilot AI users can accept using their current account. "
        "New users will set a password during onboarding. "
        "If you did not expect this invitation, you can safely ignore this email.</p>"
        "</div></body></html>"
    )

    return EmailMessage(
        to_email=to_email,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
    )


def render_owner_activation_email(
    *, email: str, organization: str, token: str, expires_at: datetime, requires_password: bool
) -> EmailMessage:
    # A fragment keeps the bearer secret out of HTTP request paths and access logs.
    link = f"{get_settings().frontend_base_url}/activate-owner#token={quote(token, safe='')}"
    action = (
        "Set your password and activate your workspace."
        if requires_password else "Activate your owner membership using your existing account."
    )
    expiry = expires_at.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    return EmailMessage(
        to_email=email,
        subject="Activate your KnowledgePilot AI workspace",
        text_body=(
            f"Your application for {organization} was approved. {action}\n\n"
            f"{link}\n\nThis single-use link expires at {expiry}. "
            "If you did not request this workspace, ignore this email."
        ),
        html_body=(
            f"<p>Your application for <strong>{html.escape(organization)}</strong> was approved. {action}</p>"
            f'<p><a href="{html.escape(link, quote=True)}">Activate workspace</a></p>'
            f"<p>This single-use link expires at {expiry}. "
            "If you did not request this workspace, ignore this email.</p>"
        ),
    )


def send_email_in_background(message: EmailMessage) -> None:
    """Deliver an email in a FastAPI BackgroundTask without crashing the request."""
    try:
        sender = get_email_sender()
        sender.send(message)
    except EmailDeliveryError as exc:
        logger.warning(
            "Background email delivery failed for recipient=%s: %s",
            message.to_email,
            exc,
        )
    except Exception:
        logger.exception(
            "Unexpected error during background email delivery for recipient=%s",
            message.to_email,
        )
