import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.organization import Organization
from app.models.organization_settings import OrganizationSettings
from app.services.organization import OrganizationNotFoundError, get_organization_by_id


def build_default_organization_settings(
    organization: Organization,
) -> OrganizationSettings:
    """Build default profile and policy settings for a newly created organization."""
    return OrganizationSettings(
        organization_id=organization.id,
        display_name=organization.name,
    )


def get_or_create_organization_settings(
    db: Session,
    organization_id: uuid.UUID,
) -> OrganizationSettings:
    """Return an organization's settings, creating default settings if none exist."""
    organization = get_organization_by_id(db, organization_id)
    if organization is None:
        raise OrganizationNotFoundError("Organization not found.")

    settings = db.get(OrganizationSettings, organization_id)
    if settings is not None:
        return settings

    settings = build_default_organization_settings(organization)
    db.add(settings)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.get(OrganizationSettings, organization_id)
        if existing is None:
            raise
        return existing

    db.refresh(settings)
    return settings


def update_organization_settings(
    db: Session,
    *,
    organization_id: uuid.UUID,
    updates: dict[str, object],
) -> OrganizationSettings:
    """Partially update an organization's profile and policy settings."""
    settings = get_or_create_organization_settings(db, organization_id)

    for field_name, value in updates.items():
        setattr(settings, field_name, value)

    db.commit()
    db.refresh(settings)
    return settings
