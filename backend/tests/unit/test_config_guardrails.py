"""Configuration guardrail tests for production security posture."""

import pytest

from app.core.config import Settings


def _base_env() -> dict[str, str]:
    return {
        "ENVIRONMENT": "production",
        "DEBUG": "false",
        "DATABASE_URL": "postgresql+asyncpg://u:p@localhost:5432/db",
        "DATABASE_URL_SYNC": "postgresql://u:p@localhost:5432/db",
        "REDIS_URL": "redis://localhost:6379/0",
        "JWT_SECRET_KEY": "0123456789abcdef0123456789abcdef",
        "CORS_ORIGINS": "https://portal.example.com",
        "AUTH_COOKIE_SECURE": "true",
        "AUTH_COOKIE_SAMESITE": "none",
        "S3_ACCESS_KEY": "prod-access-key-real",
        "S3_SECRET_KEY": "prod-secret-key-real",
        "LLM_PROVIDER": "mock",
        "EMBEDDING_PROVIDER": "mock",
    }


def test_production_rejects_wildcard_cors_without_override(monkeypatch):
    env = _base_env()
    env["CORS_ORIGINS"] = "*"
    for key, value in env.items():
        monkeypatch.setenv(key, value)

    with pytest.raises(Exception):
        Settings()


def test_production_allows_wildcard_cors_with_explicit_override(monkeypatch):
    env = _base_env()
    env["CORS_ORIGINS"] = "*"
    env["ALLOW_WILDCARD_CORS_IN_PRODUCTION"] = "true"
    for key, value in env.items():
        monkeypatch.setenv(key, value)

    settings = Settings()
    assert settings.CORS_ORIGINS == "*"


def test_production_rejects_short_jwt_secret(monkeypatch):
    env = _base_env()
    env["JWT_SECRET_KEY"] = "short-secret"
    for key, value in env.items():
        monkeypatch.setenv(key, value)

    with pytest.raises(Exception):
        Settings()
