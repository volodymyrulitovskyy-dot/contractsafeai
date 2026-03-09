"""Authentication endpoints - signup, login, profile."""

import hashlib
import re
import secrets
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.auth_roles import is_admin_email, role_for_email
from app.core.security import (
    hash_password, verify_password, create_access_token,
    validate_password_strength, verify_auth0_id_token,
)
from app.core.config import get_settings
from app.middleware.auth import get_current_user, CurrentUser
from app.models.tenant import Tenant
from app.models.user import User
from app.schemas.auth import (
    SignupRequest,
    LoginRequest,
    Auth0LoginRequest,
    TokenResponse,
    UserResponse,
)
from app.services.audit import log_audit_event

settings = get_settings()
router = APIRouter(prefix="/auth", tags=["auth"])


def _auth_mode() -> str:
    return settings.AUTH_MODE.strip().lower()


def _local_auth_enabled() -> bool:
    return _auth_mode() in {"local", "hybrid"}


def _auth0_enabled() -> bool:
    return _auth_mode() in {"auth0", "hybrid"}


def _should_force_admin(email: str) -> bool:
    return is_admin_email(email, settings.AUTH_ADMIN_EMAILS)


def _role_for_email(email: str, default_role: str) -> str:
    return role_for_email(email, default_role, settings.AUTH_ADMIN_EMAILS)


def _apply_admin_override(user: User) -> bool:
    if _should_force_admin(user.email) and user.role != "admin":
        user.role = "admin"
        return True
    return False


def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=settings.AUTH_COOKIE_NAME,
        value=token,
        max_age=settings.AUTH_COOKIE_MAX_AGE_SECONDS,
        httponly=True,
        secure=settings.AUTH_COOKIE_SECURE,
        samesite=settings.AUTH_COOKIE_SAMESITE,
        domain=settings.AUTH_COOKIE_DOMAIN or None,
        path="/",
    )


def _clear_session_cookie(response: Response) -> None:
    response.delete_cookie(
        key=settings.AUTH_COOKIE_NAME,
        domain=settings.AUTH_COOKIE_DOMAIN or None,
        path="/",
    )


async def _generate_unique_tenant_slug(db: AsyncSession, tenant_name: str) -> str:
    base_slug = re.sub(r"[^a-z0-9]+", "-", tenant_name.lower()).strip("-") or "tenant"
    base_slug = base_slug[:90]  # Leave room for a random uniqueness suffix.

    # Always suffix with random entropy to avoid collisions under concurrent signups.
    for _ in range(20):
        candidate = f"{base_slug}-{secrets.token_hex(3)}"
        result = await db.execute(select(Tenant.id).where(Tenant.slug == candidate))
        if result.scalar_one_or_none() is None:
            return candidate

    # Extremely defensive fallback.
    return f"tenant-{secrets.token_hex(8)}"


@router.post("/signup", response_model=TokenResponse, status_code=201)
async def signup(
    request: SignupRequest,
    req: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    """Create a new tenant + admin user."""
    if not _local_auth_enabled():
        raise HTTPException(
            status_code=403,
            detail="Local signup is disabled. Use Auth0/Google sign-in.",
        )

    # Validate email format
    if not re.match(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$", request.email):
        raise HTTPException(400, "Invalid email format")

    # Validate password strength
    valid, msg = validate_password_strength(request.password)
    if not valid:
        raise HTTPException(400, msg)

    # Check if email already exists (across all tenants for MVP)
    result = await db.execute(select(User).where(User.email == request.email))
    if result.scalars().first():
        raise HTTPException(409, "Email already registered")

    # Create tenant
    slug = await _generate_unique_tenant_slug(db, request.organization_name)

    tenant = Tenant(name=request.organization_name, slug=slug)
    db.add(tenant)
    await db.flush()

    # Create owner user
    user = User(
        tenant_id=tenant.id,
        email=request.email,
        password_hash=hash_password(request.password),
        full_name=request.full_name,
        role=_role_for_email(request.email, "owner"),
        last_login=datetime.now(timezone.utc),
    )
    db.add(user)
    await db.flush()

    # Audit log
    await log_audit_event(
        db, tenant.id, user.id, "user_signup", "user", user.id,
        {"email": request.email},
        ip_address=req.client.host if req.client else None,
    )

    token = create_access_token(user.id, tenant.id, user.role)
    _set_session_cookie(response, token)

    return TokenResponse(
        access_token=token,
        expires_in=settings.JWT_EXPIRATION_MINUTES * 60,
        user_id=user.id,
        tenant_id=tenant.id,
        role=user.role,
    )


MAX_FAILED_ATTEMPTS = 5
LOCKOUT_DURATION_SECONDS = 900  # 15 minutes


def _get_lockout_key(email: str) -> str:
    digest = hashlib.sha256(email.strip().lower().encode("utf-8")).hexdigest()
    return f"login_lockout:{digest}"


def _get_failed_key(email: str) -> str:
    digest = hashlib.sha256(email.strip().lower().encode("utf-8")).hexdigest()
    return f"login_failed:{digest}"


def _check_account_lockout(email: str) -> tuple[bool, int]:
    """Check if account is locked out. Returns (is_locked, seconds_remaining)."""
    try:
        from app.core.redis import redis_client
        lockout_key = _get_lockout_key(email)
        ttl = redis_client.ttl(lockout_key)
        if ttl and ttl > 0:
            return True, ttl
    except Exception:
        pass  # Fail open if Redis is unavailable
    return False, 0


def _record_failed_login(email: str) -> int:
    """Record a failed login attempt. Returns current failure count."""
    try:
        from app.core.redis import redis_client
        failed_key = _get_failed_key(email)
        count = redis_client.incr(failed_key)
        redis_client.expire(failed_key, LOCKOUT_DURATION_SECONDS)

        if count >= MAX_FAILED_ATTEMPTS:
            lockout_key = _get_lockout_key(email)
            redis_client.setex(lockout_key, LOCKOUT_DURATION_SECONDS, "locked")
            redis_client.delete(failed_key)

        return count
    except Exception:
        return 0


def _clear_failed_logins(email: str):
    """Clear failed login counter on successful login."""
    try:
        from app.core.redis import redis_client
        redis_client.delete(_get_failed_key(email))
        redis_client.delete(_get_lockout_key(email))
    except Exception:
        pass


@router.post("/login", response_model=TokenResponse)
async def login(
    request: LoginRequest,
    req: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    """Authenticate and return JWT token."""
    if not _local_auth_enabled():
        raise HTTPException(
            status_code=403,
            detail="Local login is disabled. Use Auth0/Google sign-in.",
        )

    # Check account lockout
    is_locked, seconds_remaining = _check_account_lockout(request.email)
    if is_locked:
        # Do not write tenant-scoped audit rows when identity is unknown.
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Account temporarily locked. Try again in {seconds_remaining} seconds.",
        )

    result = await db.execute(
        select(User).where(User.email == request.email, User.is_active == True)
    )
    user = result.scalars().first()

    if not user or not verify_password(request.password, user.password_hash):
        # Record failed attempt
        fail_count = _record_failed_login(request.email)

        if user:
            await log_audit_event(
                db, user.tenant_id, user.id,
                "login_failed", "user", user.id,
                {"email": request.email, "attempt": fail_count},
                ip_address=req.client.host if req.client else None,
            )

        remaining = MAX_FAILED_ATTEMPTS - fail_count
        if remaining > 0:
            raise HTTPException(401, f"Invalid email or password. {remaining} attempts remaining.")
        else:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Account locked for {LOCKOUT_DURATION_SECONDS // 60} minutes due to too many failed attempts.",
            )

    # Successful login - clear failed attempts
    _clear_failed_logins(request.email)

    # Update last login
    user.last_login = datetime.now(timezone.utc)
    _apply_admin_override(user)
    await db.flush()

    await log_audit_event(
        db, user.tenant_id, user.id, "user_login", "user", user.id,
        ip_address=req.client.host if req.client else None,
    )

    token = create_access_token(user.id, user.tenant_id, user.role)
    _set_session_cookie(response, token)

    return TokenResponse(
        access_token=token,
        expires_in=settings.JWT_EXPIRATION_MINUTES * 60,
        user_id=user.id,
        tenant_id=user.tenant_id,
        role=user.role,
    )


@router.post("/auth0/login", response_model=TokenResponse)
async def auth0_login(
    request: Auth0LoginRequest,
    req: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    """Authenticate using an Auth0 ID token (Google via Auth0 Universal Login)."""
    if not _auth0_enabled():
        raise HTTPException(
            status_code=403,
            detail="Auth0 login is disabled. Use local email/password auth.",
        )

    try:
        claims = verify_auth0_id_token(request.id_token)
    except ValueError as exc:
        if "not configured" in str(exc).lower():
            raise HTTPException(status_code=500, detail=str(exc))
        raise HTTPException(status_code=401, detail=str(exc))

    email = (claims.get("email") or "").strip().lower()
    if not email:
        raise HTTPException(status_code=400, detail="Auth0 token missing email claim")
    if claims.get("email_verified") is False:
        raise HTTPException(status_code=401, detail="Email is not verified with identity provider")

    full_name = (claims.get("name") or claims.get("nickname") or email.split("@")[0]).strip()

    result = await db.execute(
        select(User).where(User.email == email, User.is_active == True).order_by(User.created_at.asc())
    )
    user = result.scalars().first()

    if not user:
        organization_name = (request.organization_name or f"{full_name}'s Workspace").strip()
        slug = await _generate_unique_tenant_slug(db, organization_name)
        tenant = Tenant(name=organization_name, slug=slug)
        db.add(tenant)
        await db.flush()

        user = User(
            tenant_id=tenant.id,
            email=email,
            password_hash=hash_password(secrets.token_urlsafe(48)),
            full_name=full_name,
            role=_role_for_email(email, "owner"),
            last_login=datetime.now(timezone.utc),
        )
        db.add(user)
        await db.flush()

        await log_audit_event(
            db, tenant.id, user.id, "user_signup_auth0", "user", user.id,
            {"email": email, "provider": "auth0"},
            ip_address=req.client.host if req.client else None,
        )
    else:
        user.last_login = datetime.now(timezone.utc)
        _apply_admin_override(user)
        await db.flush()
        await log_audit_event(
            db, user.tenant_id, user.id, "user_login_auth0", "user", user.id,
            {"email": email, "provider": "auth0"},
            ip_address=req.client.host if req.client else None,
        )

    token = create_access_token(user.id, user.tenant_id, user.role)
    _set_session_cookie(response, token)
    return TokenResponse(
        access_token=token,
        expires_in=settings.JWT_EXPIRATION_MINUTES * 60,
        user_id=user.id,
        tenant_id=user.tenant_id,
        role=user.role,
    )


@router.post("/logout")
async def logout(response: Response):
    """Clear session cookie."""
    _clear_session_cookie(response)
    return {"status": "ok"}


@router.get("/me", response_model=UserResponse)
async def get_profile(
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    result = await db.execute(
        select(User).where(
            User.id == current_user.user_id,
            User.tenant_id == current_user.tenant_id,
            User.is_active == True,
        )
    )
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=401, detail="User not found or inactive")

    return UserResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        tenant_id=user.tenant_id,
        is_active=user.is_active,
    )
