"""Extraction models - runs and extracted fields with provenance."""

import uuid
from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import String, DateTime, Text, Float, Integer, ForeignKey, Index, JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.database import Base


class ExtractionRun(Base):
    __tablename__ = "extraction_runs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id"), nullable=False, index=True
    )
    contract_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("contracts.id"), nullable=False, index=True
    )
    document_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("contract_documents.id"), nullable=False
    )

    # Model provenance
    model_provider: Mapped[str] = mapped_column(String(50), nullable=False)
    model_name: Mapped[str] = mapped_column(String(100), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(50), nullable=False)

    # Results
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="pending"
    )  # pending, running, completed, partial, failed
    raw_output: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    parsed_output: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    confidence_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Timing
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )

    # Relationships
    contract = relationship("Contract", back_populates="extraction_runs")
    fields = relationship("ExtractedField", back_populates="extraction_run", lazy="selectin")

    __table_args__ = (
        Index("ix_extraction_runs_tenant_status_created", "tenant_id", "status", "created_at"),
        Index("ix_extraction_runs_tenant_contract_created", "tenant_id", "contract_id", "created_at"),
    )


class ExtractedField(Base):
    __tablename__ = "extracted_fields"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id"), nullable=False, index=True
    )
    extraction_run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("extraction_runs.id"), nullable=False, index=True
    )
    contract_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("contracts.id"), nullable=False, index=True
    )
    document_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("contract_documents.id"), nullable=False
    )

    # Field data
    field_name: Mapped[str] = mapped_column(String(100), nullable=False)
    field_value: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    field_type: Mapped[str] = mapped_column(
        String(30), nullable=False, default="string"
    )  # string, date, number, boolean, json

    # Provenance / Citations
    page_number: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    char_offset_start: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    char_offset_end: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    source_snippet: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Confidence
    confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    needs_review: Mapped[bool] = mapped_column(default=False)

    # Human override
    human_verified: Mapped[bool] = mapped_column(default=False)
    human_value: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    verified_by: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )

    __table_args__ = (
        Index("ix_extracted_fields_contract_field", "contract_id", "field_name"),
        Index("ix_extracted_fields_tenant_contract_field", "tenant_id", "contract_id", "field_name"),
        Index("ix_extracted_fields_tenant_review", "tenant_id", "needs_review", "human_verified", "created_at"),
    )

    # Relationships
    extraction_run = relationship("ExtractionRun", back_populates="fields")
