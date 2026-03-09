"""Contract model - the canonical record."""

import uuid
from datetime import datetime, date, timezone
from typing import Optional
from sqlalchemy import String, DateTime, Date, Text, ForeignKey, Index, Float
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.database import Base


class Contract(Base):
    __tablename__ = "contracts"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    contract_type: Mapped[Optional[str]] = mapped_column(
        String(50), nullable=True
    )  # MSA, SOW, amendment, order_form, NDA, other
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="draft"
    )  # draft, active, expired, terminated, pending_review

    # Parties
    party_a: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    party_b: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    # Dates
    effective_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    expiration_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    renewal_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    notice_period_days: Mapped[Optional[int]] = mapped_column(nullable=True)

    # Financial
    total_value: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    currency: Mapped[Optional[str]] = mapped_column(String(3), nullable=True, default="USD")
    payment_terms: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Metadata
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    tags: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # JSON array as text
    risk_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Parent contract for amendments/SOWs
    parent_contract_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("contracts.id"), nullable=True
    )

    # Auto-renewal
    auto_renew: Mapped[Optional[bool]] = mapped_column(nullable=True)
    renewal_term_months: Mapped[Optional[int]] = mapped_column(nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    __table_args__ = (
        Index("ix_contracts_tenant_status", "tenant_id", "status"),
        Index("ix_contracts_tenant_type", "tenant_id", "contract_type"),
        Index("ix_contracts_tenant_created", "tenant_id", "created_at"),
        Index("ix_contracts_tenant_updated", "tenant_id", "updated_at"),
        Index("ix_contracts_tenant_expiration", "tenant_id", "expiration_date"),
    )

    # Relationships
    tenant = relationship("Tenant", back_populates="contracts")
    documents = relationship("ContractDocument", back_populates="contract", lazy="selectin")
    extraction_runs = relationship("ExtractionRun", back_populates="contract", lazy="selectin")
    milestones = relationship("Milestone", back_populates="contract", lazy="selectin")
    deliverables = relationship("Deliverable", back_populates="contract", lazy="selectin")
    obligations = relationship("Obligation", back_populates="contract", lazy="selectin")
    approval_workflows = relationship("ContractApprovalWorkflow", back_populates="contract", lazy="selectin")
    parent = relationship("Contract", remote_side="Contract.id", lazy="selectin")
