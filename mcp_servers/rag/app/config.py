from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DATA_PATH = BASE_DIR / "data" / "exams_db.json"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    HOST: str = "0.0.0.0"
    PORT: int = 8002
    LOG_LEVEL: str = "INFO"

    MCP_SERVER_NAME: str = "mcp-rag-exames"
    MCP_SERVER_VERSION: str = "1.0.0"

    API_KEY: str = Field(
        default="",
        description="Se definida, exigida no header X-API-Key. Vazia desativa auth.",
    )

    EMBEDDING_MODEL: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    EXAMS_DATA_PATH: Path = DEFAULT_DATA_PATH
    FAISS_INDEX_TYPE: str = Field(
        default="flat_ip",
        description="Tipo de índice FAISS: flat_ip (inner product, cosseno com vetores normalizados) ou flat_l2.",
    )
    DEFAULT_TOP_K: int = 5
    MAX_TOP_K: int = 20


settings = Settings()
