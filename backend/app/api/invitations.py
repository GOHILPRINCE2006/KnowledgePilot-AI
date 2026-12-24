from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.invitation import (
    InvitationAcceptRequest,
    InvitationAcceptResponse,
    InvitationPreviewResponse,
)
from app.schemas.organization import OrganizationMembershipRead
from app.schemas.user import UserRead
from app.services.invitation import (
    accept_invitation,
    get_invitation_preview,
    InvitationAlreadyAcceptedError,
    InvitationExpiredError,
    InvitationNotFoundError,
    InvitationRevokedError,
    OnboardingDetailsRequiredError,
    PasswordPolicyError,
)
from app.services.organization import (
    MembershipAlreadyExistsError,
    OrganizationAccountInactiveError,
    OrganizationNotFoundError,
    OrganizationSuspendedError,
)

router = APIRouter(prefix="/invitations", tags=["invitations"])


@router.get("/{token}", response_model=InvitationPreviewResponse)
def preview_invitation(
    token: str,
    db: Session = Depends(get_db),
) -> InvitationPreviewResponse:
    """Preview an invitation link without consuming the token or exposing hashes."""
    try:
        invitation, organization, requires_account_setup = get_invitation_preview(
            db, token=token
        )
    except InvitationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    return InvitationPreviewResponse(
        organization_name=organization.name,
        organization_slug=organization.slug,
        email=invitation.email,
        role=invitation.role,
        status=invitation.status,
        expires_at=invitation.expires_at,
        requires_account_setup=requires_account_setup,
    )


@router.post("/accept", response_model=InvitationAcceptResponse)
def accept_organization_invitation(
    payload: InvitationAcceptRequest,
    db: Session = Depends(get_db),
) -> InvitationAcceptResponse:
    """Accept an organization invitation (new user onboarding or existing user join)."""
    try:
        user, membership, created_new_account = accept_invitation(
            db,
            token=payload.token,
            full_name=payload.full_name,
            password=payload.password,
        )
    except InvitationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except InvitationAlreadyAcceptedError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except (InvitationExpiredError, InvitationRevokedError) as exc:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail=str(exc),
        ) from exc
    except OrganizationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except (OrganizationSuspendedError, OrganizationAccountInactiveError) as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except MembershipAlreadyExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except (OnboardingDetailsRequiredError, PasswordPolicyError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    return InvitationAcceptResponse(
        message="Invitation accepted successfully",
        created_new_account=created_new_account,
        user=UserRead.model_validate(user),
        membership=OrganizationMembershipRead.model_validate(membership),
    )
