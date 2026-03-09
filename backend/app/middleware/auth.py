"""Authentication and tenant middleware."""

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db
from app.core.roles import normalize_profile_role
from app.core.security import decode_access_token
from app.models.user import User

settings = get_settings()
security = HTTPBearer(auto_error=False)


class CurrentUser:
    """Authenticated user context."""

    def __init__(self, user_id: str, tenant_id: str, role: str, email: str = ""):
        self.user_id = user_id
        self.tenant_id = tenant_id
        self.role = role
        self.email = email


async def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    db: AsyncSession = Depends(get_db),
) -> CurrentUser:
    token: str | None = None
    if credentials and credentials.credentials:
        token = credentials.credentials
    else:
        token = request.cookies.get(settings.AUTH_COOKIE_NAME)
        if token:
            token = token.strip()

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )

    try:
        payload = decode_access_token(token)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        )

    user_id = payload.get("sub")
    tenant_id = payload.get("tenant_id")
    role = payload.get("role")

    if not all([user_id, tenant_id, role]):
        raise HTTPException(status_code=401, detail="Invalid token payload")

    # Verify user still exists and is active
    result = await db.execute(
        select(User).where(User.id == user_id, User.is_active == True)
    )
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=401, detail="User not found or inactive")
    if user.tenant_id != tenant_id:
        raise HTTPException(status_code=401, detail="Invalid token tenant context")

    # Determine effective role, then check admin email override
    effective_role = normalize_profile_role(user.role or role)
    admin_emails_raw = settings.AUTH_ADMIN_EMAILS.strip()
    if admin_emails_raw and user.email:
        admin_emails = {e.strip().lower() for e in admin_emails_raw.split(",") if e.strip()}
        if user.email.strip().lower() in admin_emails:
            effective_role = "admin"

    return CurrentUser(
        user_id=user_id,
        tenant_id=user.tenant_id,
        role=effective_role,
        email=user.email,
    )


def require_role(*roles: str):
    """Dependency factory for role-based access control."""

    async def check_role(current_user: CurrentUser = Depends(get_current_user)):
        if current_user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires role: {', '.join(roles)}",
            )
        return current_user

    return check_role
