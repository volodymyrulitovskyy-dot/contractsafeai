"""Review task model for human-in-the-loop workflows."""

import uuid
from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import String, DateTime, Text, JSON, ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column
from app.core.database import Base


class ReviewTask(Base):
    __tablename__ = "review_tasks"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id"), nullable=False, index=True
    )
    contract_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("contracts.id"), nullable=True
    )
    document_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("contract_documents.id"), nullable=True
    )

    review_type: Mapped[str] = mapped_column(
        String(50), nullable=False
    )  # low_confidence_extraction, classification, matching, merge_suggestion, field_verification
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending"
    )  # pending, in_progress, approved, rejected, skipped
    priority: Mapped[str] = mapped_column(String(10), default="medium")  # low, medium, high, critical

    title: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    context: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    resolution: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    assigned_to: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    resolved_by: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )

    __table_args__ = (
        Index("ix_review_tenant_status", "tenant_id", "status"),
        Index("ix_review_tenant_type", "tenant_id", "review_type"),
        Index("ix_review_tenant_status_priority_created", "tenant_id", "status", "priority", "created_at"),
    )
