"""ContractDocument model - individual uploaded files."""

import uuid
from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import String, DateTime, Text, Integer, ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.database import Base


class ContractDocument(Base):
    __tablename__ = "contract_documents"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id"), nullable=False, index=True
    )
    contract_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("contracts.id"), nullable=True, index=True
    )

    # File metadata
    filename: Mapped[str] = mapped_column(String(500), nullable=False)
    file_hash: Mapped[str] = mapped_column(String(64), nullable=False)  # SHA-256
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(500), nullable=False)
    page_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # Classification
    document_type: Mapped[Optional[str]] = mapped_column(
        String(50), nullable=True
    )  # MSA, SOW, amendment, order_form, NDA, other
    classification_confidence: Mapped[Optional[float]] = mapped_column(nullable=True)

    # Processing status
    processing_status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="uploaded"
    )  # uploaded, extracting_text, classifying, matching, extracting_fields, indexing, completed, failed
    processing_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    text_content: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    ocr_applied: Mapped[bool] = mapped_column(default=False)

    # Version tracking
    version: Mapped[int] = mapped_column(Integer, default=1)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    __table_args__ = (
        Index("ix_docs_tenant_hash", "tenant_id", "file_hash"),
        Index("ix_docs_tenant_filename", "tenant_id", "filename"),
        Index("ix_docs_tenant_status_created", "tenant_id", "processing_status", "created_at"),
        Index("ix_docs_tenant_contract_created", "tenant_id", "contract_id", "created_at"),
    )

    # Relationships
    contract = relationship("Contract", back_populates="documents")
    chunks = relationship("DocumentChunk", back_populates="document", lazy="selectin")
