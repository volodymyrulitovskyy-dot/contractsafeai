"""Extraction profile API endpoints."""

from typing import Literal, Optional

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.middleware.auth import CurrentUser, get_current_user, require_role
from app.services.audit import log_audit_event
from app.services.extraction_profile import (
    get_extraction_profile_async,
    upsert_extraction_profile_async,
)

router = APIRouter(prefix="/extraction", tags=["extraction"])


class ExtractionFieldConfig(BaseModel):
    key: str = Field(..., min_length=1, max_length=64)
    label: str = Field(..., min_length=1, max_length=120)
    type: Literal["string", "long_text", "number", "date", "boolean"] = "string"
    enabled: bool = True
    description: Optional[str] = Field(default="", max_length=500)
    source: Optional[Literal["standard", "custom"]] = None


class ExtractionTablesConfig(BaseModel):
    billing_milestones: bool = True
    revenue_milestones: bool = True
    deliverables: bool = True
    obligations: bool = True


class ExtractionProfilePayload(BaseModel):
    fields: list[ExtractionFieldConfig] = Field(default_factory=list)
    tables: ExtractionTablesConfig = Field(default_factory=ExtractionTablesConfig)
    capture_notes: Optional[str] = Field(default="", max_length=3000)


@router.get("/profile")
async def get_profile(
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    return await get_extraction_profile_async(db, current_user.tenant_id)


@router.put("/profile")
async def update_profile(
    payload: ExtractionProfilePayload,
    req: Request,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(require_role("owner", "admin")),
):
    normalized = await upsert_extraction_profile_async(
        db=db,
        tenant_id=current_user.tenant_id,
        profile_payload=payload.model_dump(),
    )
    await log_audit_event(
        db=db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="extraction_profile_updated",
        resource_type="tenant",
        resource_id=current_user.tenant_id,
        details={"fields": len(normalized.get("fields", [])), "tables": normalized.get("tables", {})},
        ip_address=req.client.host if req.client else None,
    )
    return normalized
