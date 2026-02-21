"""Tenant isolation enforcement."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.middleware.auth import CurrentUser


def tenant_filter(query, model, current_user: CurrentUser):
    """Apply tenant_id filter to any query."""
    return query.where(model.tenant_id == current_user.tenant_id)
