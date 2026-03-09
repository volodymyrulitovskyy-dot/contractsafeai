"""Obligation model - who/what/when commitments."""

import uuid
from datetime import datetime, date, timezone
from typing import Optional
from sqlalchemy import String, DateTime, Date, Text, Float, ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.database import Base


class Obligation(Base):
    __tablename__ = "obligations"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id"), nullable=False, index=True
    )
    contract_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("contracts.id"), nullable=False, index=True
    )
    document_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("contract_documents.id"), nullable=True
    )

    title: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    obligated_party: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    obligation_type: Mapped[Optional[str]] = mapped_column(
        String(50), nullable=True
    )  # payment, delivery, reporting, compliance, notification
    due_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    recurring: Mapped[bool] = mapped_column(default=False)
    frequency: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)  # monthly, quarterly, annually
    status: Mapped[str] = mapped_column(String(20), default="active")

    # Provenance
    source_page: Mapped[Optional[int]] = mapped_column(nullable=True)
    source_snippet: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )

    __table_args__ = (
        Index("ix_obligations_tenant_due_status", "tenant_id", "due_date", "status"),
    )

    contract = relationship("Contract", back_populates="obligations")
