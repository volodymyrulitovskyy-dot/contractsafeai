"""Security tests - cross-tenant access, injection, privilege escalation."""

import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from app.main import app


@pytest_asyncio.fixture
async def client():
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac


async def _create_tenant_user(client, email, org):
    res = await client.post("/api/v1/auth/signup", json={
        "email": email,
        "password": "SecurePass123!@#",
        "full_name": "Test User",
        "organization_name": org,
    })
    return res.json()


@pytest.mark.asyncio
async def test_cross_tenant_isolation(client):
    """Verify Tenant A cannot see Tenant B's contracts."""
    # Create two tenants
    tenant_a = await _create_tenant_user(client, "a_sec@example.com", "Tenant A")
    tenant_b = await _create_tenant_user(client, "b_sec@example.com", "Tenant B")

    headers_a = {"Authorization": f"Bearer {tenant_a['access_token']}"}
    headers_b = {"Authorization": f"Bearer {tenant_b['access_token']}"}

    # Tenant A creates a contract
    res = await client.post("/api/v1/contracts", json={
        "title": "Secret Contract A",
        "party_a": "Company A",
    }, headers=headers_a)
    contract_a_id = res.json()["id"]

    # Tenant B should NOT see Tenant A's contract
    res = await client.get("/api/v1/contracts", headers=headers_b)
    contracts_b = res.json()["items"]
    contract_ids = [c["id"] for c in contracts_b]
    assert contract_a_id not in contract_ids, "Cross-tenant data leak detected!"

    # Tenant B should get 404 trying to access Tenant A's contract directly
    res = await client.get(f"/api/v1/contracts/{contract_a_id}", headers=headers_b)
    assert res.status_code == 404, "Direct cross-tenant access should return 404"


@pytest.mark.asyncio
async def test_unauthenticated_access_blocked(client):
    """All protected endpoints should reject unauthenticated requests."""
    endpoints = [
        ("GET", "/api/v1/contracts"),
        ("POST", "/api/v1/contracts"),
        ("GET", "/api/v1/reviews"),
        ("POST", "/api/v1/search"),
        ("POST", "/api/v1/chat"),
    ]
    for method, path in endpoints:
        if method == "GET":
            res = await client.get(path)
        else:
            res = await client.post(path, json={})
        assert res.status_code in (401, 403, 422), \
            f"{method} {path} returned {res.status_code} without auth"


@pytest.mark.asyncio
async def test_invalid_jwt_rejected(client):
    """Tampered/invalid JWT should be rejected."""
    headers = {"Authorization": "Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.invalid"}
    res = await client.get("/api/v1/contracts", headers=headers)
    assert res.status_code == 401


@pytest.mark.asyncio
async def test_sql_injection_prevented(client):
    """SQL injection attempts should be handled safely."""
    user = await _create_tenant_user(client, "sqli_sec@example.com", "SQLi Test")
    headers = {"Authorization": f"Bearer {user['access_token']}"}

    # Attempt SQL injection via search
    res = await client.get(
        "/api/v1/contracts?search=' OR '1'='1",
        headers=headers,
    )
    assert res.status_code == 200
    # Should return empty, not all records
    assert res.json()["total"] == 0


@pytest.mark.asyncio
async def test_oversized_input_rejected(client):
    """Extremely large inputs should be rejected."""
    user = await _create_tenant_user(client, "size_sec@example.com", "Size Test")
    headers = {"Authorization": f"Bearer {user['access_token']}"}

    # Very long title
    res = await client.post("/api/v1/contracts", json={
        "title": "A" * 10000,
    }, headers=headers)
    assert res.status_code in (400, 422)


@pytest.mark.asyncio
async def test_weak_password_rejected(client):
    """Weak passwords should be rejected."""
    weak_passwords = [
        "short",
        "nouppercase123!",
        "NOLOWERCASE123!",
        "NoDigitsHere!!!",
        "NoSpecialChar123",
    ]
    for i, pwd in enumerate(weak_passwords):
        res = await client.post("/api/v1/auth/signup", json={
            "email": f"weak{i}_sec@example.com",
            "password": pwd,
            "full_name": "Test",
            "organization_name": "Test",
        })
        assert res.status_code in (400, 422), \
            f"Weak password '{pwd}' was accepted"
