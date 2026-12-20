"""Health check endpoint."""

from fastapi import APIRouter

from app.config import get_settings

router = APIRouter(prefix="/api", tags=["Health"])


@router.get("/health")
def health_check():
    """Basic readiness probe."""
    settings = get_settings()
    return {
        "status": "ok",
        "app": settings.app_name,
        "ai_provider": settings.active_provider,
        "ai_configured": settings.is_ai_configured,
        "ai_model": settings.active_model,
        "openai_configured": settings.is_openai_configured,
        "openai_model": settings.openai_model,
    }
