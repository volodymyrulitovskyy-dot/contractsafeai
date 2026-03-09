"""Contract schemas."""

from datetime import date, datetime
from typing import Optional
from pydantic import BaseModel, Field


class ContractCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=500)
    contract_type: Optional[str] = None
    party_a: Optional[str] = None
    party_b: Optional[str] = None
    effective_date: Optional[date] = None
    expiration_date: Optional[date] = None
    total_value: Optional[float] = None
    currency: Optional[str] = "USD"
    description: Optional[str] = None


class ContractUpdate(BaseModel):
    title: Optional[str] = Field(None, max_length=500)
    contract_type: Optional[str] = None
    status: Optional[str] = None
    party_a: Optional[str] = None
    party_b: Optional[str] = None
    effective_date: Optional[date] = None
    expiration_date: Optional[date] = None
    renewal_date: Optional[date] = None
    notice_period_days: Optional[int] = None
    total_value: Optional[float] = None
    currency: Optional[str] = None
    payment_terms: Optional[str] = None
    description: Optional[str] = None
    auto_renew: Optional[bool] = None
    renewal_term_months: Optional[int] = None


class DocumentResponse(BaseModel):
    id: str
    filename: str
    file_hash: str
    file_size: int
    mime_type: str
    document_type: Optional[str] = None
    classification_confidence: Optional[float] = None
    processing_status: str
    page_count: Optional[int] = None
    ocr_applied: bool
    version: int
    created_at: datetime

    class Config:
        from_attributes = True


class MilestoneResponse(BaseModel):
    id: str
    title: str
    description: Optional[str] = None
    milestone_type: str
    due_date: Optional[date] = None
    amount: Optional[float] = None
    currency: Optional[str] = None
    status: str
    source_page: Optional[int] = None
    confidence: Optional[float] = None

    class Config:
        from_attributes = True


class DeliverableResponse(BaseModel):
    id: str
    title: str
    description: Optional[str] = None
    unit_type: Optional[str] = None
    quantity: Optional[float] = None
    unit_price: Optional[float] = None
    total_price: Optional[float] = None
    due_date: Optional[date] = None
    status: str
    confidence: Optional[float] = None

    class Config:
        from_attributes = True


class ObligationResponse(BaseModel):
    id: str
    title: str
    description: Optional[str] = None
    obligated_party: Optional[str] = None
    obligation_type: Optional[str] = None
    due_date: Optional[date] = None
    recurring: bool
    frequency: Optional[str] = None
    status: str
    confidence: Optional[float] = None

    class Config:
        from_attributes = True


class ExtractedFieldResponse(BaseModel):
    id: str
    field_name: str
    field_value: Optional[str] = None
    field_type: str
    page_number: Optional[int] = None
    source_snippet: Optional[str] = None
    confidence: Optional[float] = None
    needs_review: bool
    human_verified: bool
    human_value: Optional[str] = None

    class Config:
        from_attributes = True


class ContractResponse(BaseModel):
    id: str
    title: str
    contract_type: Optional[str] = None
    status: str
    party_a: Optional[str] = None
    party_b: Optional[str] = None
    effective_date: Optional[date] = None
    expiration_date: Optional[date] = None
    renewal_date: Optional[date] = None
    notice_period_days: Optional[int] = None
    total_value: Optional[float] = None
    currency: Optional[str] = None
    payment_terms: Optional[str] = None
    description: Optional[str] = None
    risk_score: Optional[float] = None
    auto_renew: Optional[bool] = None
    parent_contract_id: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    documents: list[DocumentResponse] = []
    milestones: list[MilestoneResponse] = []
    deliverables: list[DeliverableResponse] = []
    obligations: list[ObligationResponse] = []

    class Config:
        from_attributes = True


class ContractListResponse(BaseModel):
    id: str
    title: str
    contract_name: Optional[str] = None
    customer_name: Optional[str] = None
    contract_type: Optional[str] = None
    status: str
    party_a: Optional[str] = None
    party_b: Optional[str] = None
    effective_date: Optional[date] = None
    expiration_date: Optional[date] = None
    total_value: Optional[float] = None
    document_count: int = 0
    created_at: datetime

    class Config:
        from_attributes = True


class ContractListPage(BaseModel):
    items: list[ContractListResponse]
    total: int
    page: int
    page_size: int
    total_pages: int
