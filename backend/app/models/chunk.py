"""Document chunk model for search and RAG."""

import uuid
from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import String, DateTime, Text, Integer, Float, ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship
from pgvector.sqlalchemy import Vector
from app.core.database import Base
from app.core.config import get_settings

settings = get_settings()


class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id"), nullable=False, index=True
    )
    document_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("contract_documents.id"), nullable=False, index=True
    )
    contract_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("contracts.id"), nullable=True, index=True
    )

    # Chunk content
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    page_number: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    char_offset_start: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    char_offset_end: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # Embedding vector
    embedding = mapped_column(Vector(settings.EMBEDDING_DIMENSIONS), nullable=True)

    # Full-text search
    fts_vector = mapped_column(Text, nullable=True)  # Will use tsvector via raw SQL

    # Metadata
    token_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )

    __table_args__ = (
        Index("ix_chunks_tenant_document", "tenant_id", "document_id"),
        Index("ix_chunks_tenant_contract", "tenant_id", "contract_id"),
        Index("ix_chunks_tenant_contract_page", "tenant_id", "contract_id", "page_number"),
        Index("ix_chunks_tenant_created", "tenant_id", "created_at"),
    )

    document = relationship("ContractDocument", back_populates="chunks")
