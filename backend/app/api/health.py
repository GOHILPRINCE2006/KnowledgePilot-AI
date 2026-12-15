from fastapi import APIRouter

router = APIRouter(tags=["health"])


@router.get("/health")
def health_check() -> dict[str, str]:
    """Return the health status of the KnowledgePilot AI service."""
    return {
        "status": "ok",
        "service": "KnowledgePilot AI",
    }
