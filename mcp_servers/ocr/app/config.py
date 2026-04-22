from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    HOST: str = "0.0.0.0"
    PORT: int = 8001
    LOG_LEVEL: str = "INFO"

    MCP_SERVER_NAME: str = "mcp-ocr-vision"
    MCP_SERVER_VERSION: str = "1.0.0"

    API_KEY: str = Field(
        default="",
        description="Se definida, exigida no header X-API-Key. Vazia desativa auth.",
    )

    GOOGLE_CLOUD_API_KEY: str = Field(
        default="",
        description=(
            "API key do Google Cloud (Vision API). Alternativa a "
            "GOOGLE_APPLICATION_CREDENTIALS. Se ambas preenchidas, a API key "
            "tem precedência."
        ),
    )
    GOOGLE_APPLICATION_CREDENTIALS: Path | None = Field(
        default=None,
        description=(
            "Caminho do JSON da service account. Usado quando "
            "GOOGLE_CLOUD_API_KEY não está definida."
        ),
    )

    DEFAULT_MODE: str = Field(
        default="document",
        description="Modo default de extração: 'document' (denso) ou 'text' (esparso).",
    )
    MAX_IMAGE_BYTES: int = Field(
        default=10 * 1024 * 1024,
        description="Limite do payload decodificado da imagem (bytes).",
    )
    REQUEST_TIMEOUT_S: float = Field(
        default=30.0,
        description="Timeout da chamada à Vision API (segundos).",
    )


settings = Settings()
