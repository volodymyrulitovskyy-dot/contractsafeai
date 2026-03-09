"""Application configuration via environment variables."""

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    # App
    APP_NAME: str = "contract.AI"
    APP_VERSION: str = "0.1.0"
    DEBUG: bool = False
    ENVIRONMENT: str = "development"  # development | staging | production | test
    LOG_LEVEL: str = "INFO"
    DATABASE_INIT_ON_STARTUP: bool = True
    DATABASE_AUTO_CREATE_RUNTIME_INDEXES: bool = True

    # Database
    DATABASE_URL: str = "postgresql+asyncpg://contractsaveai:localdev123@localhost:5432/contractsaveai"
    DATABASE_URL_SYNC: str = "postgresql://contractsaveai:localdev123@localhost:5432/contractsaveai"
    DB_ASYNC_POOL_SIZE: int = 20
    DB_ASYNC_MAX_OVERFLOW: int = 10
    DB_ASYNC_POOL_TIMEOUT_SECONDS: int = 30
    DB_ASYNC_POOL_RECYCLE_SECONDS: int = 1800
    DB_SYNC_POOL_SIZE: int = 10
    DB_SYNC_MAX_OVERFLOW: int = 5
    DB_SYNC_POOL_TIMEOUT_SECONDS: int = 30
    DB_SYNC_POOL_RECYCLE_SECONDS: int = 1800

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
    AUTH_ADMIN_EMAILS: str = ""
    JWT_SECRET_KEY: str = "change-me-in-production"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRATION_MINUTES: int = 60
    AUTH_COOKIE_NAME: str = "contract_ai_session"
    AUTH_COOKIE_SECURE: bool = False
    AUTH_COOKIE_SAMESITE: str = "lax"  # lax | strict | none
    AUTH_COOKIE_DOMAIN: str = ""
    AUTH_COOKIE_MAX_AGE_SECONDS: int = 3600
    PASSWORD_MIN_LENGTH: int = 12
    CORS_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"
    ALLOW_WILDCARD_CORS_IN_PRODUCTION: bool = False
    DESKTOP_SYNC_ALLOW_ANY_PATH: bool = True
    DESKTOP_SYNC_ALLOWED_ROOTS: str = ""

    # Google Drive sync
    GOOGLE_SERVICE_ACCOUNT_JSON: str = ""

    # AI Providers
    LLM_PROVIDER: str = "anthropic"  # anthropic | openai | mock
    ANTHROPIC_API_KEY: str = ""
    ANTHROPIC_MODEL: str = "claude-sonnet-4-20250514"
    OPENAI_API_KEY: str = ""
    EMBEDDING_PROVIDER: str = "openai"  # openai | mock
    EMBEDDING_MODEL: str = "text-embedding-3-small"
    EMBEDDING_DIMENSIONS: int = 1536

    # LLM Settings
    LLM_MODEL: str = "claude-sonnet-4-20250514"
    LLM_MAX_TOKENS: int = 4096
    LLM_TEMPERATURE: float = 0.0

    # Rate Limiting
    RATE_LIMIT_PER_MINUTE: int = 60
    RATE_LIMIT_READ_PER_MINUTE: int = 240
    RATE_LIMIT_WRITE_PER_MINUTE: int = 80
    RATE_LIMIT_AUTH_PER_MINUTE: int = 20
    RATE_LIMIT_UPLOAD_PER_MINUTE: int = 12

    # File Upload
    MAX_UPLOAD_SIZE_MB: int = 50
    MAX_BULK_UPLOAD_COUNT: int = 2400
    ALLOWED_FILE_TYPES: list[str] = ["application/pdf"]

    # HTTP/API security
    SECURITY_HEADERS_ENABLED: bool = True
    HTTPS_ONLY: bool = False
    MAX_REQUEST_BODY_BYTES: int = 62914560  # 60 MiB
    CONTENT_SECURITY_POLICY: str = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"
    REFERRER_POLICY: str = "no-referrer"
    X_FRAME_OPTIONS: str = "DENY"
    PERMISSIONS_POLICY: str = "accelerometer=(), camera=(), geolocation=(), gyroscope=(), magnetometer=(), microphone=(), payment=(), usb=()"
    HSTS_MAX_AGE_SECONDS: int = 63072000
    HSTS_INCLUDE_SUBDOMAINS: bool = True
    HSTS_PRELOAD: bool = False
    SEARCH_USE_LEGACY_STRUCTURED_AGGREGATION: bool = False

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
        "AUTH_ADMIN_EMAILS",
        "JWT_SECRET_KEY",
        "JWT_ALGORITHM",
        "AUTH_COOKIE_NAME",
        "AUTH_COOKIE_SAMESITE",
        "AUTH_COOKIE_DOMAIN",
        "INGESTION_MODE",
        "SOURCE_SYNC_MODE",
        "DESKTOP_SYNC_ALLOWED_ROOTS",
        "GOOGLE_SERVICE_ACCOUNT_JSON",
        "CORS_ORIGINS",
        "LLM_PROVIDER",
        "ANTHROPIC_API_KEY",
        "ANTHROPIC_MODEL",
        "OPENAI_API_KEY",
        "EMBEDDING_PROVIDER",
        "EMBEDDING_MODEL",
        "LLM_MODEL",
        "LOG_LEVEL",
        "ENVIRONMENT",
        "CONTENT_SECURITY_POLICY",
        "REFERRER_POLICY",
        "X_FRAME_OPTIONS",
        "PERMISSIONS_POLICY",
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

    @field_validator("DATABASE_URL_SYNC", mode="after")
    @classmethod
    def normalize_database_url_sync(cls, value: str):
        normalized = value.strip()
        if normalized.startswith("postgres://"):
            normalized = "postgresql://" + normalized[len("postgres://"):]
        if normalized.startswith("postgresql://"):
            # Force psycopg v3 so engine connect_args (prepare_threshold) are applied.
            normalized = "postgresql+psycopg://" + normalized[len("postgresql://"):]
        return normalized

    @field_validator(
        "DATABASE_INIT_ON_STARTUP",
        "DATABASE_AUTO_CREATE_RUNTIME_INDEXES",
        "DESKTOP_SYNC_ALLOW_ANY_PATH",
        "ALLOW_WILDCARD_CORS_IN_PRODUCTION",
        "AUTH_COOKIE_SECURE",
        "SECURITY_HEADERS_ENABLED",
        "HTTPS_ONLY",
        "HSTS_INCLUDE_SUBDOMAINS",
        "HSTS_PRELOAD",
        "SEARCH_USE_LEGACY_STRUCTURED_AGGREGATION",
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

    @field_validator("ENVIRONMENT", mode="after")
    @classmethod
    def validate_environment(cls, value: str):
        normalized = value.strip().lower()
        if normalized not in {"development", "staging", "production", "test"}:
            raise ValueError("ENVIRONMENT must be one of: development, staging, production, test")
        return normalized

    @field_validator("JWT_SECRET_KEY", mode="after")
    @classmethod
    def validate_jwt_secret_strength(cls, value: str):
        secret = value.strip()
        if len(secret) < 16:
            raise ValueError("JWT_SECRET_KEY must be at least 16 characters")
        return secret

    @field_validator("CORS_ORIGINS", mode="after")
    @classmethod
    def validate_cors_origins(cls, value: str):
        origins = [o.strip() for o in value.split(",") if o.strip()]
        if not origins:
            raise ValueError("CORS_ORIGINS must include at least one origin")
        return ",".join(origins)

    @field_validator(
        "RATE_LIMIT_PER_MINUTE",
        "RATE_LIMIT_READ_PER_MINUTE",
        "RATE_LIMIT_WRITE_PER_MINUTE",
        "RATE_LIMIT_AUTH_PER_MINUTE",
        "RATE_LIMIT_UPLOAD_PER_MINUTE",
        "AUTH_COOKIE_MAX_AGE_SECONDS",
        mode="after",
    )
    @classmethod
    def validate_rate_limits(cls, value: int):
        if value <= 0:
            raise ValueError("Rate limits must be positive integers")
        return value

    @field_validator(
        "DB_ASYNC_POOL_SIZE",
        "DB_ASYNC_MAX_OVERFLOW",
        "DB_ASYNC_POOL_TIMEOUT_SECONDS",
        "DB_ASYNC_POOL_RECYCLE_SECONDS",
        "DB_SYNC_POOL_SIZE",
        "DB_SYNC_MAX_OVERFLOW",
        "DB_SYNC_POOL_TIMEOUT_SECONDS",
        "DB_SYNC_POOL_RECYCLE_SECONDS",
        mode="after",
    )
    @classmethod
    def validate_pool_settings(cls, value: int):
        if value < 0:
            raise ValueError("Database pool settings cannot be negative")
        return value

    @field_validator("MAX_REQUEST_BODY_BYTES", mode="after")
    @classmethod
    def validate_max_request_body_bytes(cls, value: int):
        if value <= 0:
            raise ValueError("MAX_REQUEST_BODY_BYTES must be > 0")
        return value

    @field_validator("X_FRAME_OPTIONS", mode="after")
    @classmethod
    def validate_x_frame_options(cls, value: str):
        normalized = value.strip().upper()
        if normalized not in {"DENY", "SAMEORIGIN"}:
            raise ValueError("X_FRAME_OPTIONS must be DENY or SAMEORIGIN")
        return normalized

    @field_validator("AUTH_COOKIE_SAMESITE", mode="after")
    @classmethod
    def validate_cookie_samesite(cls, value: str):
        normalized = value.strip().lower()
        if normalized not in {"lax", "strict", "none"}:
            raise ValueError("AUTH_COOKIE_SAMESITE must be one of: lax, strict, none")
        return normalized

    @model_validator(mode="after")
    def validate_llm_api_key_required(self):
        if self.LLM_PROVIDER != "mock" and self.ENVIRONMENT != "test":
            if not self.ANTHROPIC_API_KEY and not self.OPENAI_API_KEY:
                raise ValueError(
                    "ANTHROPIC_API_KEY or OPENAI_API_KEY must be set when LLM_PROVIDER is not 'mock'"
                )
        return self

    @model_validator(mode="after")
    def validate_production_secrets(self):
        is_production = self.ENVIRONMENT == "production"
        dev_jwt_defaults = {
            "change-me-in-production",
            "change-me-in-production-use-openssl-rand",
            "change-me-in-production-use-openssl-rand-hex-64",
            "dev-local-jwt-secret-change-before-production-2026",
        }
        if is_production:
            if self.JWT_SECRET_KEY.strip() in dev_jwt_defaults:
                raise ValueError(
                    "JWT_SECRET_KEY must not be the default dev value in production"
                )
            s3_placeholders = {"minioadmin", "minioadmin123", "placeholder", "CHANGE_ME"}
            if self.S3_ACCESS_KEY.strip() in s3_placeholders:
                raise ValueError(
                    "S3_ACCESS_KEY must not be a placeholder value in production"
                )
            if self.S3_SECRET_KEY.strip() in s3_placeholders:
                raise ValueError(
                    "S3_SECRET_KEY must not be a placeholder value in production"
                )
        return self

    @model_validator(mode="after")
    def validate_production_security_requirements(self):
        insecure_values = {
            "change-me-in-production",
            "change-me-in-production-use-openssl-rand",
            "change-me-in-production-use-openssl-rand-hex-64",
        }
        is_production = self.ENVIRONMENT == "production"
        if is_production:
            if self.DEBUG:
                raise ValueError("DEBUG must be false in production")
            if len(self.JWT_SECRET_KEY.strip()) < 32:
                raise ValueError("JWT_SECRET_KEY must be at least 32 characters in production")
            if self.JWT_SECRET_KEY.strip() in insecure_values:
                raise ValueError("JWT_SECRET_KEY cannot be a known placeholder in production")
            origins = [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]
            if "*" in origins and not self.ALLOW_WILDCARD_CORS_IN_PRODUCTION:
                raise ValueError("Wildcard CORS is not allowed in production")
            if not self.SECURITY_HEADERS_ENABLED:
                raise ValueError("SECURITY_HEADERS_ENABLED must be true in production")
            if not self.AUTH_COOKIE_SECURE:
                raise ValueError("AUTH_COOKIE_SECURE must be true in production")
            if self.AUTH_COOKIE_SAMESITE != "none":
                raise ValueError("AUTH_COOKIE_SAMESITE must be 'none' in production for cross-origin web sessions")
        if self.AUTH_COOKIE_SAMESITE == "none" and not self.AUTH_COOKIE_SECURE:
            raise ValueError("AUTH_COOKIE_SECURE must be true when AUTH_COOKIE_SAMESITE=none")
        return self

    model_config = {"env_file": ".env", "case_sensitive": True}


@lru_cache()
def get_settings() -> Settings:
    return Settings()
