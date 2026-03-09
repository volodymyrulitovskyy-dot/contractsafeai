"""Unit tests for endpoint-aware rate limiting policy helpers."""

from starlette.requests import Request

from app.middleware.rate_limit import (
    _actor_identifier,
    _normalize_path,
    _policy_for_request,
)
from app.core.security import create_access_token


def _build_request(path: str, method: str = "GET", headers: dict | None = None) -> Request:
    raw_headers = []
    for k, v in (headers or {}).items():
        raw_headers.append((k.lower().encode("latin-1"), v.encode("latin-1")))
    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": method,
        "scheme": "https",
        "path": path,
        "raw_path": path.encode("latin-1"),
        "query_string": b"",
        "headers": raw_headers,
        "client": ("203.0.113.9", 443),
        "server": ("testserver", 443),
    }
    return Request(scope)


def test_normalize_path_collapses_dynamic_segments():
    normalized = _normalize_path("/api/v1/contracts/123e4567-e89b-12d3-a456-426614174000/fields/42")
    assert normalized == "/api/v1/contracts/:id/fields/:id"


def test_policy_auth_path():
    request = _build_request("/api/v1/auth/login", method="POST")
    policy, _ = _policy_for_request(request)
    assert policy == "auth"


def test_policy_upload_path():
    request = _build_request("/api/v1/documents/upload", method="POST")
    policy, _ = _policy_for_request(request)
    assert policy == "upload"


def test_policy_write_method():
    request = _build_request("/api/v1/contracts", method="PATCH")
    policy, _ = _policy_for_request(request)
    assert policy == "write"


def test_policy_read_method():
    request = _build_request("/api/v1/contracts", method="GET")
    policy, _ = _policy_for_request(request)
    assert policy == "read"


def test_actor_identifier_prefers_user_identity_when_token_present():
    token = create_access_token("user-1", "tenant-1", "admin")
    request = _build_request(
        "/api/v1/contracts",
        method="GET",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert _actor_identifier(request) == "user:tenant-1:user-1"

