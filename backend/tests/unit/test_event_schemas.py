"""Unit tests for pipeline event schemas and publishing."""

from app.schemas.events import (
    ContractMatchedEvent,
    DocumentClassifiedEvent,
    DocumentUploadedEvent,
    ExtractionCompletedEvent,
    IndexUpdatedEvent,
    ReviewRequiredEvent,
    TextExtractedEvent,
)
from app.services import event_bus


def test_event_models_cover_required_types():
    events = [
        DocumentUploadedEvent(
            tenant_id="tenant-1",
            document_id="doc-1",
            filename="sample.pdf",
            file_hash="abc",
            file_size=123,
        ),
        TextExtractedEvent(
            tenant_id="tenant-1",
            document_id="doc-1",
            page_count=4,
            ocr_applied=False,
            char_count=1200,
        ),
        DocumentClassifiedEvent(
            tenant_id="tenant-1",
            document_id="doc-1",
            document_type="MSA",
            confidence=0.9,
        ),
        ContractMatchedEvent(
            tenant_id="tenant-1",
            document_id="doc-1",
            matched_contract_id="contract-1",
        ),
        ExtractionCompletedEvent(
            tenant_id="tenant-1",
            document_id="doc-1",
            extraction_run_id="run-1",
            status="completed",
            confidence=0.87,
        ),
        IndexUpdatedEvent(
            tenant_id="tenant-1",
            document_id="doc-1",
            chunk_count=12,
            embedding_count=12,
        ),
        ReviewRequiredEvent(
            tenant_id="tenant-1",
            document_id="doc-1",
            review_type="matching",
            priority="medium",
            reason="confidence below threshold",
        ),
    ]

    assert {e.event_type for e in events} == {
        "DocumentUploaded",
        "TextExtracted",
        "DocumentClassified",
        "ContractMatched",
        "ExtractionCompleted",
        "IndexUpdated",
        "ReviewRequired",
    }


def test_publish_event_is_fail_open(monkeypatch):
    class _RedisStub:
        def xadd(self, *args, **kwargs):
            raise RuntimeError("redis unavailable")

    monkeypatch.setattr(event_bus, "redis_client", _RedisStub())

    event = DocumentUploadedEvent(
        tenant_id="tenant-1",
        document_id="doc-1",
        filename="sample.pdf",
        file_hash="abc",
        file_size=123,
    )
    # Should not raise even if Redis is down.
    event_bus.publish_pipeline_event(event)
