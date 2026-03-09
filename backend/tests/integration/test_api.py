"""Integration tests for the API - happy path end-to-end."""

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


@pytest.mark.asyncio
async def test_health_check(client: AsyncClient):
    response = await client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert "version" in data


@pytest.mark.asyncio
async def test_signup_and_login(client: AsyncClient):
    # Signup
    signup_data = {
        "email": "test@example.com",
        "password": "TestPassword123!",
        "full_name": "Test User",
        "organization_name": "Test Org",
    }
    response = await client.post("/api/v1/auth/signup", json=signup_data)
    assert response.status_code == 201
    data = response.json()
    assert "access_token" in data
    assert data["role"] == "owner"
    token = data["access_token"]

    # Login
    login_data = {
        "email": "test@example.com",
        "password": "TestPassword123!",
    }
    response = await client.post("/api/v1/auth/login", json=login_data)
    assert response.status_code == 200
    assert "access_token" in response.json()

    return token


@pytest.mark.asyncio
async def test_contracts_crud(client: AsyncClient):
    # Signup first
    signup_data = {
        "email": "crud@example.com",
        "password": "TestPassword123!",
        "full_name": "CRUD User",
        "organization_name": "CRUD Org",
    }
    response = await client.post("/api/v1/auth/signup", json=signup_data)
    token = response.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Create contract
    contract_data = {
        "title": "Test MSA - Acme Corp",
        "contract_type": "MSA",
        "party_a": "My Company",
        "party_b": "Acme Corp",
    }
    response = await client.post(
        "/api/v1/contracts", json=contract_data, headers=headers
    )
    assert response.status_code == 201
    contract = response.json()
    contract_id = contract["id"]
    assert contract["title"] == "Test MSA - Acme Corp"

    # List contracts
    response = await client.get("/api/v1/contracts", headers=headers)
    assert response.status_code == 200
    data = response.json()
    assert data["total"] >= 1

    # Get contract
    response = await client.get(f"/api/v1/contracts/{contract_id}", headers=headers)
    assert response.status_code == 200
    assert response.json()["id"] == contract_id

    # Update contract
    response = await client.patch(
        f"/api/v1/contracts/{contract_id}",
        json={"status": "active", "total_value": 50000},
        headers=headers,
    )
    assert response.status_code == 200
    assert response.json()["status"] == "active"
    assert response.json()["total_value"] == 50000


@pytest.mark.asyncio
async def test_unauthorized_access(client: AsyncClient):
    response = await client.get("/api/v1/contracts")
    assert response.status_code == 401  # No auth header


@pytest.mark.asyncio
async def test_invalid_token(client: AsyncClient):
    headers = {"Authorization": "Bearer invalid-token-here"}
    response = await client.get("/api/v1/contracts", headers=headers)
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_password_too_weak(client: AsyncClient):
    signup_data = {
        "email": "weak@example.com",
        "password": "weak",
        "full_name": "Weak User",
        "organization_name": "Weak Org",
    }
    response = await client.post("/api/v1/auth/signup", json=signup_data)
    assert response.status_code == 422 or response.status_code == 400


@pytest.mark.asyncio
async def test_duplicate_email(client: AsyncClient):
    signup_data = {
        "email": "duplicate@example.com",
        "password": "TestPassword123!",
        "full_name": "First User",
        "organization_name": "First Org",
    }
    await client.post("/api/v1/auth/signup", json=signup_data)

    # Second signup with same email
    signup_data["organization_name"] = "Second Org"
    response = await client.post("/api/v1/auth/signup", json=signup_data)
    assert response.status_code == 409


@pytest.mark.asyncio
async def test_search_endpoint(client: AsyncClient):
    # Signup
    response = await client.post("/api/v1/auth/signup", json={
        "email": "search@example.com",
        "password": "TestPassword123!",
        "full_name": "Search User",
        "organization_name": "Search Org",
    })
    token = response.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Search (should return empty)
    response = await client.post(
        "/api/v1/search",
        json={"query": "payment terms", "search_type": "keyword"},
        headers=headers,
    )
    assert response.status_code == 200
    data = response.json()
    assert "results" in data


@pytest.mark.asyncio
async def test_review_queue(client: AsyncClient):
    response = await client.post("/api/v1/auth/signup", json={
        "email": "review@example.com",
        "password": "TestPassword123!",
        "full_name": "Review User",
        "organization_name": "Review Org",
    })
    token = response.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Get reviews (should be empty)
    response = await client.get("/api/v1/reviews", headers=headers)
    assert response.status_code == 200

    # Get review counts
    response = await client.get("/api/v1/reviews/counts", headers=headers)
    assert response.status_code == 200
    assert "total" in response.json()
