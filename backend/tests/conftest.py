"""Test configuration and fixtures."""

import os
import pytest

# Force test settings before any imports
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///./test.db"
os.environ["DATABASE_URL_SYNC"] = "sqlite:///./test.db"
os.environ["REDIS_URL"] = "redis://localhost:6379/15"
os.environ["JWT_SECRET_KEY"] = "test-secret-key-do-not-use-in-production"
os.environ["LLM_PROVIDER"] = "mock"
os.environ["EMBEDDING_PROVIDER"] = "mock"
os.environ["S3_ENDPOINT_URL"] = "http://localhost:9000"
os.environ["LOG_LEVEL"] = "WARNING"

# Ensure a clean SQLite database for each pytest invocation.
for suffix in ("", "-wal", "-shm"):
    db_path = f"./test.db{suffix}"
    if os.path.exists(db_path):
        os.remove(db_path)
