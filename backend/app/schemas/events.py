"""Pipeline event schemas for ingestion and AI processing lifecycle."""

import uuid
from datetime import datetime, timezone
from typing import Literal, Optional

from pydantic import BaseModel, Field


class BasePipelineEvent(BaseModel):
    event_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    tenant_id: str
    document_id: str
    contract_id: Optional[str] = None
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class DocumentUploadedEvent(BasePipelineEvent):
    event_type: Literal["DocumentUploaded"] = "DocumentUploaded"
    filename: str
    file_hash: str
    file_size: int


class TextExtractedEvent(BasePipelineEvent):
    event_type: Literal["TextExtracted"] = "TextExtracted"
    page_count: int
    ocr_applied: bool
    char_count: int


class DocumentClassifiedEvent(BasePipelineEvent):
    event_type: Literal["DocumentClassified"] = "DocumentClassified"
    document_type: str
    confidence: float


class ContractMatchedEvent(BasePipelineEvent):
    event_type: Literal["ContractMatched"] = "ContractMatched"
    matched_contract_id: str


class ExtractionCompletedEvent(BasePipelineEvent):
    event_type: Literal["ExtractionCompleted"] = "ExtractionCompleted"
    extraction_run_id: Optional[str] = None
    status: str
    confidence: Optional[float] = None
    model_name: Optional[str] = None
    prompt_version: Optional[str] = None


class IndexUpdatedEvent(BasePipelineEvent):
    event_type: Literal["IndexUpdated"] = "IndexUpdated"
    chunk_count: int
    embedding_count: int


class ReviewRequiredEvent(BasePipelineEvent):
    event_type: Literal["ReviewRequired"] = "ReviewRequired"
    review_type: str
    priority: str
    reason: str


PipelineEvent = (
    DocumentUploadedEvent
    | TextExtractedEvent
    | DocumentClassifiedEvent
    | ContractMatchedEvent
    | ExtractionCompletedEvent
    | IndexUpdatedEvent
    | ReviewRequiredEvent
)

