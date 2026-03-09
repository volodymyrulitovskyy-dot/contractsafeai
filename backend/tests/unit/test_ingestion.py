"""Unit tests for ingestion service."""

import pytest
from app.services.ingestion import (
    validate_file_type,
    malware_scan,
    chunk_document,
    classify_document,
)


class TestFileValidation:
    def test_valid_pdf(self):
        content = b"%PDF-1.4 test content"
        valid, msg = validate_file_type(content, "test.pdf", "application/pdf")
        assert valid

    def test_invalid_extension(self):
        content = b"%PDF-1.4 test content"
        valid, msg = validate_file_type(content, "test.docx", "application/pdf")
        assert not valid
        assert "PDF" in msg

    def test_invalid_magic_bytes(self):
        content = b"PK\x03\x04 not a pdf"
        valid, msg = validate_file_type(content, "test.pdf", "application/pdf")
        assert not valid
        assert "valid PDF" in msg

    def test_invalid_mime_type(self):
        content = b"%PDF-1.4 test content"
        valid, msg = validate_file_type(content, "test.pdf", "text/html")
        assert not valid


class TestMalwareScan:
    def test_empty_file(self):
        safe, msg = malware_scan(b"", "test.pdf")
        assert not safe
        assert "Empty" in msg

    def test_valid_file(self):
        safe, msg = malware_scan(b"%PDF-1.4 content here", "test.pdf")
        assert safe


class TestChunking:
    def test_single_page_small(self):
        pages = [{"page_number": 1, "text": "Short text content here."}]
        chunks = chunk_document(pages, chunk_size=1000)
        assert len(chunks) == 1
        assert chunks[0]["page_number"] == 1
        assert chunks[0]["chunk_index"] == 0

    def test_multi_page(self):
        pages = [
            {"page_number": 1, "text": "Page one text."},
            {"page_number": 2, "text": "Page two text."},
            {"page_number": 3, "text": "Page three text."},
        ]
        chunks = chunk_document(pages, chunk_size=1000)
        assert len(chunks) == 3

    def test_large_page_split(self):
        long_text = "Word " * 500  # ~2500 chars
        pages = [{"page_number": 1, "text": long_text}]
        chunks = chunk_document(pages, chunk_size=500, overlap=100)
        assert len(chunks) > 1

    def test_empty_page_skipped(self):
        pages = [
            {"page_number": 1, "text": "Content"},
            {"page_number": 2, "text": "   "},
            {"page_number": 3, "text": "More content"},
        ]
        chunks = chunk_document(pages, chunk_size=1000)
        assert len(chunks) == 2

    def test_chunk_offsets(self):
        pages = [{"page_number": 1, "text": "A" * 2000}]
        chunks = chunk_document(pages, chunk_size=500, overlap=100)
        assert all("char_offset_start" in c for c in chunks)
        assert all("char_offset_end" in c for c in chunks)

    def test_null_bytes_removed_from_chunks(self):
        pages = [{"page_number": 1, "text": "Alpha\x00Beta\x00Gamma"}]
        chunks = chunk_document(pages, chunk_size=1000)
        assert len(chunks) == 1
        assert "\x00" not in chunks[0]["content"]
        assert chunks[0]["content"] == "AlphaBetaGamma"


class TestClassification:
    def test_msa_keyword(self):
        text = "This is a Master Service Agreement between parties."
        doc_type, confidence = classify_document(text)
        assert doc_type == "MSA"
        assert confidence > 0.5

    def test_sow_keyword(self):
        text = "Statement of Work for the consulting engagement."
        doc_type, confidence = classify_document(text)
        assert doc_type == "SOW"
        assert confidence > 0.5

    def test_nda_keyword(self):
        text = "Non-Disclosure Agreement entered into by and between."
        doc_type, confidence = classify_document(text)
        assert doc_type == "NDA"
        assert confidence > 0.5

    def test_amendment_keyword(self):
        text = "This Amendment to the agreement dated January 1, 2024."
        doc_type, confidence = classify_document(text)
        assert doc_type == "amendment"
        assert confidence > 0.5

    def test_unknown(self):
        text = "Lorem ipsum dolor sit amet consectetur adipiscing elit."
        doc_type, confidence = classify_document(text)
        assert doc_type == "other"
        assert confidence < 0.5

    def test_classification_handles_nul_bytes(self):
        text = "Non-Disclosure\x00 Agreement entered into by and between."
        doc_type, confidence = classify_document(text)
        assert doc_type == "NDA"
        assert confidence > 0.5

    def test_confidentiality_reference_alone_does_not_force_nda(self):
        text = (
            "The supplier shall protect confidential information and follow "
            "the confidentiality policy. This is a software services contract."
        )
        doc_type, confidence = classify_document(text)
        assert doc_type in {"MSA", "other"}

    def test_single_strong_order_form_label_wins_over_weak_terms(self):
        text = (
            "Subscription Order Form\n"
            "This order includes pricing and commercial details.\n"
            "Confidential information may be exchanged."
        )
        doc_type, confidence = classify_document(text)
        assert doc_type == "order_form"
        assert confidence >= 0.58
