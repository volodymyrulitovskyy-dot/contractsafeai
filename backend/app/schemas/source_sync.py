"""Schemas for bulk source-sync job requests and status."""

from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator


class SourceSyncRequest(BaseModel):
    source_type: Literal["google_drive", "desktop_path"]
    source: str = Field(..., min_length=1, max_length=2000)
    recursive: bool = True
    max_files: int = Field(1000, ge=1, le=50000)
    contract_id: Optional[str] = None

    @model_validator(mode="after")
    def validate_source(self):
        if not self.source.strip():
            raise ValueError("source is required")
        return self


class SourceSyncSummary(BaseModel):
    discovered_files: int = 0
    processed_files: int = 0
    uploaded_files: int = 0
    queued_for_ingestion: int = 0
    skipped_duplicates: int = 0
    failed_files: int = 0
    failed_items: list[str] = []


class SourceSyncStartResponse(BaseModel):
    mode: Literal["queue", "inline"]
    status: str
    message: str
    job_id: Optional[str] = None
    result: Optional[SourceSyncSummary] = None


class SourceSyncStatusResponse(BaseModel):
    job_id: str
    status: str
    source_type: Optional[str] = None
    source: Optional[str] = None
    progress_current: int = 0
    progress_total: int = 0
    message: Optional[str] = None
    error: Optional[str] = None
    started_at: Optional[str] = None
    updated_at: Optional[str] = None
    finished_at: Optional[str] = None
    result: Optional[SourceSyncSummary] = None
