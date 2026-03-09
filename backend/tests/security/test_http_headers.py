"""Security header regression tests."""

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.main import app


@pytest_asyncio.fixture
async def client():
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac


@pytest.mark.asyncio
async def test_health_response_includes_security_headers(client):
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.headers.get("x-content-type-options") == "nosniff"
    assert response.headers.get("x-frame-options") in {"DENY", "SAMEORIGIN"}
    assert response.headers.get("referrer-policy") is not None
    assert response.headers.get("permissions-policy") is not None


@pytest.mark.asyncio
async def test_auth_response_no_store_cache_header(client):
    response = await client.post(
        "/api/v1/auth/login",
        json={"email": "missing@example.com", "password": "bad-password"},
    )
    assert response.status_code in {401, 403, 429}
    assert response.headers.get("cache-control") == "no-store"
    assert response.headers.get("pragma") == "no-cache"
