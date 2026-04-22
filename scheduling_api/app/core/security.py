import secrets

from fastapi import Depends, HTTPException, Security, status
from fastapi.security import APIKeyHeader

from app.config import Settings, get_settings

API_KEY_HEADER_NAME = "X-API-Key"

api_key_scheme = APIKeyHeader(
    name=API_KEY_HEADER_NAME,
    auto_error=False,
    description="API key for service-to-service authentication.",
)


def require_api_key(
    api_key: str | None = Security(api_key_scheme),
    settings: Settings = Depends(get_settings),
) -> str:
    if not api_key or not secrets.compare_digest(api_key, settings.schedule_api_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key.",
            headers={"WWW-Authenticate": API_KEY_HEADER_NAME},
        )
    return api_key
