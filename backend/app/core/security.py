"""Authentication and security utilities."""

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Optional

import jwt
from jwt import InvalidTokenError, PyJWKClient
from passlib.context import CryptContext

from app.core.config import get_settings

settings = get_settings()

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


def validate_password_strength(password: str) -> tuple[bool, str]:
    """Enforce strong password policy for SOC 2 compliance."""
    if len(password) < settings.PASSWORD_MIN_LENGTH:
        return False, f"Password must be at least {settings.PASSWORD_MIN_LENGTH} characters"
    if not any(c.isupper() for c in password):
        return False, "Password must contain an uppercase letter"
    if not any(c.islower() for c in password):
        return False, "Password must contain a lowercase letter"
    if not any(c.isdigit() for c in password):
        return False, "Password must contain a digit"
    if not any(c in "!@#$%^&*()_+-=[]{}|;':\",./<>?" for c in password):
        return False, "Password must contain a special character"
    return True, ""


def create_access_token(
    subject: str,
    tenant_id: str,
    role: str,
    expires_delta: Optional[timedelta] = None,
) -> str:
    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(minutes=settings.JWT_EXPIRATION_MINUTES)
    )
    payload = {
        "sub": subject,
        "tenant_id": tenant_id,
        "role": role,
        "exp": expire,
        "iat": datetime.now(timezone.utc),
        "jti": secrets.token_hex(16),
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> dict:
    return jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])


@lru_cache(maxsize=2)
def _get_jwks_client(jwks_url: str) -> PyJWKClient:
    return PyJWKClient(jwks_url)


def verify_auth0_id_token(id_token: str) -> dict:
    """Validate Auth0-issued ID token and return decoded claims."""
    if not settings.AUTH0_DOMAIN or not settings.AUTH0_CLIENT_ID:
        raise ValueError("Auth0 is not configured")

    issuer = f"https://{settings.AUTH0_DOMAIN}/"
    audience = settings.AUTH0_AUDIENCE or settings.AUTH0_CLIENT_ID
    jwks_url = f"{issuer}.well-known/jwks.json"

    try:
        signing_key = _get_jwks_client(jwks_url).get_signing_key_from_jwt(id_token).key
        return jwt.decode(
            id_token,
            signing_key,
            algorithms=["RS256"],
            audience=audience,
            issuer=issuer,
        )
    except InvalidTokenError as exc:
        raise ValueError("Invalid Auth0 token") from exc


def compute_file_hash(content: bytes) -> str:
    """SHA-256 hash for idempotent upload detection."""
    return hashlib.sha256(content).hexdigest()
