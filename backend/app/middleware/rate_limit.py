"""Rate limiting middleware with endpoint-aware policies."""

import re
import time
from threading import Lock

from fastapi import HTTPException, Request, status

from app.core.config import get_settings
from app.core.security import decode_access_token

settings = get_settings()
_fallback_lock = Lock()
_fallback_counts: dict[str, tuple[int, float]] = {}

_UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[1-5][0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}$")
_HEX24_RE = re.compile(r"^[0-9a-fA-F]{24}$")
_NUMERIC_RE = re.compile(r"^\d+$")

_BYPASS_PATHS = {"/health", "/metrics", "/docs", "/redoc", "/openapi.json"}
_AUTH_PREFIXES = ("/api/v1/auth/login", "/api/v1/auth/signup", "/api/v1/auth/auth0/login")
_UPLOAD_PREFIXES = ("/api/v1/documents/upload", "/api/v1/documents/sync")
_WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _normalize_path(path: str) -> str:
    """Reduce rate-limit key cardinality by collapsing dynamic path segments."""
    segments = []
    for segment in path.strip("/").split("/"):
        if not segment:
            continue
        if _UUID_RE.match(segment) or _NUMERIC_RE.match(segment) or _HEX24_RE.match(segment):
            segments.append(":id")
        else:
            segments.append(segment.lower())
    return "/" + "/".join(segments)


def _client_ip(request: Request) -> str:
    forwarded_for = request.headers.get("x-forwarded-for", "")
    if forwarded_for:
        first_hop = forwarded_for.split(",")[0].strip()
        if first_hop:
            return first_hop
    real_ip = request.headers.get("x-real-ip", "").strip()
    if real_ip:
        return real_ip
    return request.client.host if request.client else "unknown"


def _actor_identifier(request: Request) -> str:
    """Prefer stable user/tenant identity over plain IP when token is present."""
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        token = auth_header.split(" ", 1)[1].strip()
        if token:
            try:
                payload = decode_access_token(token)
                sub = str(payload.get("sub", "")).strip()
                tenant_id = str(payload.get("tenant_id", "")).strip()
                if sub and tenant_id:
                    return f"user:{tenant_id}:{sub}"
            except Exception:
                # Ignore invalid token here; auth middleware will reject later.
                pass
    return f"ip:{_client_ip(request)}"


def _policy_for_request(request: Request) -> tuple[str, int]:
    path = request.url.path
    method = request.method.upper()
    if any(path.startswith(prefix) for prefix in _AUTH_PREFIXES):
        return "auth", settings.RATE_LIMIT_AUTH_PER_MINUTE
    if any(path.startswith(prefix) for prefix in _UPLOAD_PREFIXES):
        return "upload", settings.RATE_LIMIT_UPLOAD_PER_MINUTE
    if method in _WRITE_METHODS:
        return "write", settings.RATE_LIMIT_WRITE_PER_MINUTE
    return "read", settings.RATE_LIMIT_READ_PER_MINUTE


async def rate_limit_check(request: Request):
    """Apply endpoint-aware per-minute throttling with Redis + in-memory fallback."""
    if request.method == "OPTIONS":
        return
    if request.url.path in _BYPASS_PATHS:
        return

    from app.core.redis import redis_client

    policy_name, limit = _policy_for_request(request)
    actor = _actor_identifier(request)
    normalized_path = _normalize_path(request.url.path)
    key = f"rate_limit:{policy_name}:{actor}:{request.method}:{normalized_path}"

    try:
        current = redis_client.incr(key)
        if current == 1:
            redis_client.expire(key, 60)
        if int(current) > limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Rate limit exceeded for {policy_name} requests. Try again later.",
            )
    except HTTPException:
        raise
    except Exception:
        now = time.time()
        with _fallback_lock:
            count, reset_at = _fallback_counts.get(key, (0, now + 60))
            if now >= reset_at:
                count = 0
                reset_at = now + 60
            if count >= limit:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Rate limit exceeded for {policy_name} requests. Try again later.",
                )
            _fallback_counts[key] = (count + 1, reset_at)
