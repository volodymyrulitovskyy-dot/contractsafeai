"""Rate limiting middleware using Redis sliding window."""

import time
from fastapi import HTTPException, Request, status
from app.core.config import get_settings

settings = get_settings()


async def rate_limit_check(request: Request):
    """Basic rate limiter - per IP per minute."""
    from app.core.redis import redis_client

    client_ip = request.client.host if request.client else "unknown"
    key = f"rate_limit:{client_ip}"

    try:
        current = redis_client.get(key)
        if current and int(current) >= settings.RATE_LIMIT_PER_MINUTE:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded. Try again later.",
            )
        pipe = redis_client.pipeline()
        pipe.incr(key)
        pipe.expire(key, 60)
        pipe.execute()
    except HTTPException:
        raise
    except Exception:
        # If Redis is down, allow the request (fail open for availability)
        pass
