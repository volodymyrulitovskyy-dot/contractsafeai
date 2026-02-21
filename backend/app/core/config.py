"""Application configuration via environment variables."""

from pydantic import field_validator
from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    # App
    APP_NAME: str = "ContractSaveAI"
    APP_VERSION: str = "0.1.0"
    DEBUG: bool = False
    LOG_LEVEL: str = "INFO"
    DATABASE_INIT_ON_STARTUP: bool = True

    # Database
    DATABASE_URL: str = "postgresql+asyncpg://contractsaveai:localdev123@localhost:5432/contractsaveai"
    DATABASE_URL_SYNC: str = "postgresql://contractsaveai:localdev123@localhost:5432/contractsaveai"

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"
    INGESTION_MODE: str = "queue"  # queue | inline
    SOURCE_SYNC_MODE: str = "queue"  # queue | inline
    SOURCE_SYNC_MAX_FILES: int = 5000
    SOURCE_SYNC_JOB_TTL_SECONDS: int = 86400
    SOURCE_SYNC_JOB_TIMEOUT_SECONDS: int = 14400

    # S3 / MinIO
    S3_ENDPOINT_URL: str = "http://localhost:9000"
    S3_ACCESS_KEY: str = "minioadmin"
    S3_SECRET_KEY: str = "minioadmin123"
    S3_BUCKET_NAME: str = "contracts"
    S3_REGION: str = "us-east-1"

    # Auth
    AUTH_MODE: str = "local"  # local | auth0 | hybrid
    AUTH0_DOMAIN: str = ""
    AUTH0_CLIENT_ID: str = ""
    AUTH0_AUDIENCE: str = ""
    JWT_SECRET_KEY: str = "change-me-in-production"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRATION_MINUTES: int = 60
    PASSWORD_MIN_LENGTH: int = 12
    CORS_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"
    DESKTOP_SYNC_ALLOW_ANY_PATH: bool = True
    DESKTOP_SYNC_ALLOWED_ROOTS: str = ""

    # Google Drive sync
    GOOGLE_SERVICE_ACCOUNT_JSON: str = ""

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

    @field_validator(
        "DATABASE_URL",
        "DATABASE_URL_SYNC",
        "REDIS_URL",
        "S3_ENDPOINT_URL",
        "S3_ACCESS_KEY",
        "S3_SECRET_KEY",
        "S3_BUCKET_NAME",
        "S3_REGION",
        "AUTH_MODE",
        "AUTH0_DOMAIN",
        "AUTH0_CLIENT_ID",
        "AUTH0_AUDIENCE",
        "JWT_SECRET_KEY",
        "JWT_ALGORITHM",
        "INGESTION_MODE",
        "SOURCE_SYNC_MODE",
        "DESKTOP_SYNC_ALLOWED_ROOTS",
        "GOOGLE_SERVICE_ACCOUNT_JSON",
        "CORS_ORIGINS",
        "LLM_PROVIDER",
        "ANTHROPIC_API_KEY",
        "OPENAI_API_KEY",
        "EMBEDDING_PROVIDER",
        "EMBEDDING_MODEL",
        "LLM_MODEL",
        "LOG_LEVEL",
        mode="before",
    )
    @classmethod
    def strip_strings(cls, value):
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("AUTH_MODE", mode="after")
    @classmethod
    def validate_auth_mode(cls, value: str):
        normalized = value.strip().lower()
        if normalized not in {"local", "auth0", "hybrid"}:
            raise ValueError("AUTH_MODE must be one of: local, auth0, hybrid")
        return normalized

    @field_validator(
        "DATABASE_INIT_ON_STARTUP",
        "DESKTOP_SYNC_ALLOW_ANY_PATH",
        mode="before",
    )
    @classmethod
    def parse_boolish(cls, value):
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in {"1", "true", "yes", "y", "on"}:
                return True
            if normalized in {"0", "false", "no", "n", "off"}:
                return False
        return value

    @field_validator("SOURCE_SYNC_MODE", mode="after")
    @classmethod
    def validate_source_sync_mode(cls, value: str):
        normalized = value.strip().lower()
        if normalized not in {"queue", "inline"}:
            raise ValueError("SOURCE_SYNC_MODE must be one of: queue, inline")
        return normalized

    model_config = {"env_file": ".env", "case_sensitive": True}


@lru_cache()
def get_settings() -> Settings:
    return Settings()
