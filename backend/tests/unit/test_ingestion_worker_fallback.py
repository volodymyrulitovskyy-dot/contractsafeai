"""Unit tests for inline reprocessing text fallback in ingestion worker."""

from types import SimpleNamespace

from app.workers.ingestion_worker import (
    EMBEDDED_CONTENT_PREFIX,
    EMBEDDED_STORAGE_KEY,
    _build_extraction_from_existing_text,
    _should_use_existing_text_fallback,
)


def _doc(**kwargs):
    base = {
        "storage_key": EMBEDDED_STORAGE_KEY,
        "text_content": "Sample extracted contract text",
        "page_count": 7,
        "ocr_applied": False,
    }
    base.update(kwargs)
    return SimpleNamespace(**base)


def test_should_use_existing_text_fallback_when_embedded_payload_missing():
    doc = _doc()
    err = ValueError("Embedded upload content is missing")
    assert _should_use_existing_text_fallback(doc, err) is True


def test_should_not_use_fallback_when_raw_embedded_payload_is_present():
    doc = _doc(text_content=f"{EMBEDDED_CONTENT_PREFIX}abc123")
    err = ValueError("Embedded upload content is missing")
    assert _should_use_existing_text_fallback(doc, err) is False


def test_build_extraction_from_existing_text_uses_existing_text():
    doc = _doc(text_content="Line 1\nLine 2", page_count=3, ocr_applied=True)
    extraction = _build_extraction_from_existing_text(doc)
    assert extraction["full_text"] == "Line 1\nLine 2"
    assert extraction["page_count"] == 3
    assert extraction["ocr_applied"] is True
    assert len(extraction["pages"]) == 1
    assert extraction["pages"][0]["page_number"] == 1


def test_build_extraction_from_existing_text_rejects_missing_text():
    doc = _doc(text_content="  ")
    try:
        _build_extraction_from_existing_text(doc)
        assert False, "Expected ValueError for missing text"
    except ValueError as exc:
        assert "Embedded upload content is missing" in str(exc)
