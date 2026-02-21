"""Application configuration via environment variables."""

from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    # App
    APP_NAME: str = "ContractSaveAI"
    APP_VERSION: str = "0.1.0"
    DEBUG: bool = False
    LOG_LEVEL: str = "INFO"

    # Database
    DATABASE_URL: str = "postgresql+asyncpg://contractsaveai:localdev123@localhost:5432/contractsaveai"
    DATABASE_URL_SYNC: str = "postgresql://contractsaveai:localdev123@localhost:5432/contractsaveai"

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"
    INGESTION_MODE: str = "queue"  # queue | inline

    # S3 / MinIO
    S3_ENDPOINT_URL: str = "http://localhost:9000"
    S3_ACCESS_KEY: str = "minioadmin"
    S3_SECRET_KEY: str = "minioadmin123"
    S3_BUCKET_NAME: str = "contracts"
    S3_REGION: str = "us-east-1"

    # Auth
    JWT_SECRET_KEY: str = "change-me-in-production"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRATION_MINUTES: int = 60
    PASSWORD_MIN_LENGTH: int = 12
    CORS_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"

    # AI Providers
    LLM_PROVIDER: str = "anthropic"  # anthropic | openai | mock
    ANTHROPIC_API_KEY: str = ""
    OPENAI_API_KEY: str = ""
    EMBEDDING_PROVIDER: str = "openai"  # openai | mock
    EMBEDDING_MODEL: str = "text-embedding-3-small"
    EMBEDDING_DIMENSIONS: int = 1536

    # LLM Settings
    LLM_MODEL: str = "claude-sonnet-4-5-20250929"
    LLM_MAX_TOKENS: int = 4096
    LLM_TEMPERATURE: float = 0.0

    # Rate Limiting
    RATE_LIMIT_PER_MINUTE: int = 60

    # File Upload
    MAX_UPLOAD_SIZE_MB: int = 50
    MAX_BULK_UPLOAD_COUNT: int = 100
    ALLOWED_FILE_TYPES: list[str] = ["application/pdf"]

    model_config = {"env_file": ".env", "case_sensitive": True}


@lru_cache()
def get_settings() -> Settings:
    return Settings()
