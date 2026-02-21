"""Search and chat schemas."""

from typing import Optional
from pydantic import BaseModel, Field


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=1000)
    search_type: str = "hybrid"  # keyword, semantic, hybrid
    contract_types: list[str] = []
    statuses: list[str] = []
    page: int = 1
    page_size: int = 20


class SearchResult(BaseModel):
    contract_id: str
    document_id: str
    title: str
    contract_type: Optional[str] = None
    snippet: str
    page_number: Optional[int] = None
    score: float
    highlight: Optional[str] = None


class SearchResponse(BaseModel):
    results: list[SearchResult]
    total: int
    query: str
    search_type: str


class ChatMessage(BaseModel):
    role: str  # user, assistant
    content: str


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=5000)
    contract_id: Optional[str] = None  # scope to specific contract
    conversation_history: list[ChatMessage] = []


class Citation(BaseModel):
    document_id: str
    document_title: str
    page_number: Optional[int] = None
    snippet: str
    confidence: float


class ChatResponse(BaseModel):
    answer: str
    citations: list[Citation]
    retrieval_confidence: float
    model_used: str


class ReviewTaskResponse(BaseModel):
    id: str
    review_type: str
    status: str
    priority: str
    title: str
    description: Optional[str] = None
    context: Optional[dict] = None
    contract_id: Optional[str] = None
    document_id: Optional[str] = None
    created_at: str

    class Config:
        from_attributes = True


class ReviewTaskUpdate(BaseModel):
    status: str  # approved, rejected, skipped
    resolution: Optional[dict] = None


class UploadStatusResponse(BaseModel):
    document_id: str
    filename: str
    processing_status: str
    processing_error: Optional[str] = None
    contract_id: Optional[str] = None
    document_type: Optional[str] = None


class BulkUploadResponse(BaseModel):
    uploaded: int
    skipped_duplicates: int
    documents: list[UploadStatusResponse]


class FieldUpdateRequest(BaseModel):
    field_name: str
    field_value: str
    extraction_field_id: Optional[str] = None
