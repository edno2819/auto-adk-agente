from fastapi import APIRouter, Depends

from app.config import Settings, get_settings

router = APIRouter(tags=["Health"])


@router.get(
    "/health",
    summary="Liveness / readiness probe",
    response_description="Service metadata and health status.",
)
def health(settings: Settings = Depends(get_settings)) -> dict[str, str]:
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.app_version,
        "environment": settings.environment,
    }
