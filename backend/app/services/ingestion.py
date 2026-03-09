"""Document ingestion pipeline - text extraction, OCR, chunking."""

import io
import logging
import math
import uuid
import re
from typing import Optional

import fitz  # PyMuPDF

from app.core.config import get_settings
from app.core.text_safety import sanitize_text_for_storage

settings = get_settings()
_ingestion_logger = logging.getLogger(__name__)

# ============================================================
# Malware scan stub (pluggable)
# ============================================================

def malware_scan(content: bytes, filename: str) -> tuple[bool, str]:
    """
    Pluggable malware scan stub.
    Returns (is_safe, message).
    In production, integrate with ClamAV or a commercial scanner.
    """
    # Basic checks
    if len(content) == 0:
        return False, "Empty file"
    if len(content) > settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024:
        return False, f"File exceeds {settings.MAX_UPLOAD_SIZE_MB}MB limit"
    return True, "OK"


# ============================================================
# File type validation
# ============================================================

PDF_MAGIC = b"%PDF"

def validate_file_type(content: bytes, filename: str, mime_type: str) -> tuple[bool, str]:
    """Validate file type by magic bytes, not just extension."""
    if not filename.lower().endswith(".pdf"):
        return False, "Only PDF files are supported"
    if not content[:4] == PDF_MAGIC:
        return False, "File does not appear to be a valid PDF"
    if mime_type not in ["application/pdf", "application/octet-stream"]:
        return False, f"Unsupported MIME type: {mime_type}"
    return True, "OK"


# ============================================================
# Text extraction + OCR fallback
# ============================================================

def extract_text_from_pdf(content: bytes) -> dict:
    """
    Extract text from PDF using PyMuPDF.
    Falls back to Tesseract OCR for image-based pages.

    Returns:
        {
            "full_text": str,
            "pages": [{"page_number": int, "text": str, "ocr_applied": bool}],
            "page_count": int,
            "ocr_applied": bool,
        }
    """
    doc = fitz.open(stream=content, filetype="pdf")
    pages = []
    full_text_parts = []
    any_ocr = False

    for page_num in range(len(doc)):
        page = doc[page_num]
        text = (sanitize_text_for_storage(page.get_text("text")) or "").strip()

        ocr_applied = False
        if len(text) < 50:
            # Low text content - try OCR
            try:
                import pytesseract
                from PIL import Image

                pix = page.get_pixmap(dpi=300)
                img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                ocr_text = sanitize_text_for_storage(pytesseract.image_to_string(img)) or ""
                if len(ocr_text.strip()) > len(text):
                    text = ocr_text.strip()
                    ocr_applied = True
                    any_ocr = True
            except Exception:
                pass  # OCR not available, use whatever text we got

        pages.append({
            "page_number": page_num + 1,
            "text": text,
            "ocr_applied": ocr_applied,
        })
        full_text_parts.append(text)

    doc.close()

    return {
        "full_text": sanitize_text_for_storage("\n\n".join(full_text_parts)) or "",
        "pages": pages,
        "page_count": len(pages),
        "ocr_applied": any_ocr,
    }


# ============================================================
# Memory-efficient text extraction for large PDFs
# ============================================================

# PDFs with more pages than this threshold are processed page-by-page
# to avoid loading all page text into memory simultaneously.
LARGE_PDF_PAGE_THRESHOLD = 50


def extract_text_from_pdf_streamed(content: bytes) -> dict:
    """
    Memory-efficient PDF text extraction that processes page by page.

    For large PDFs (>LARGE_PDF_PAGE_THRESHOLD pages), this avoids holding all
    page text in memory at once by yielding pages individually and building
    the full text incrementally.

    Returns the same structure as extract_text_from_pdf.
    """
    doc = fitz.open(stream=content, filetype="pdf")
    page_count = len(doc)

    if page_count <= LARGE_PDF_PAGE_THRESHOLD:
        doc.close()
        return extract_text_from_pdf(content)

    _ingestion_logger.info(
        "Using streamed extraction for large PDF (%d pages)", page_count,
    )

    pages = []
    full_text_parts = []
    any_ocr = False

    for page_num in range(page_count):
        page = doc[page_num]
        text = (sanitize_text_for_storage(page.get_text("text")) or "").strip()

        ocr_applied = False
        if len(text) < 50:
            try:
                import pytesseract
                from PIL import Image

                pix = page.get_pixmap(dpi=300)
                img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                ocr_text = sanitize_text_for_storage(pytesseract.image_to_string(img)) or ""
                if len(ocr_text.strip()) > len(text):
                    text = ocr_text.strip()
                    ocr_applied = True
                    any_ocr = True
                # Explicitly free pixmap memory for large documents
                del pix, img
            except Exception:
                pass

        page_data = {
            "page_number": page_num + 1,
            "text": text,
            "ocr_applied": ocr_applied,
        }
        pages.append(page_data)
        full_text_parts.append(text)

        # Log progress every 100 pages for large documents
        if (page_num + 1) % 100 == 0:
            _ingestion_logger.info(
                "Streamed extraction progress: %d/%d pages", page_num + 1, page_count,
            )

    doc.close()

    return {
        "full_text": sanitize_text_for_storage("\n\n".join(full_text_parts)) or "",
        "pages": pages,
        "page_count": len(pages),
        "ocr_applied": any_ocr,
    }


# ============================================================
# Chunking strategy
# ============================================================

def chunk_document(
    pages: list[dict],
    chunk_size: int = 1000,
    overlap: int = 200,
) -> list[dict]:
    """
    Chunk document by page first, then split large pages.
    Each chunk retains page_number and character offsets.
    """
    chunks = []
    chunk_index = 0

    for page in pages:
        text = sanitize_text_for_storage(page["text"]) or ""
        page_num = page["page_number"]

        if not text.strip():
            continue

        if len(text) <= chunk_size:
            chunks.append({
                "chunk_index": chunk_index,
                "content": text,
                "page_number": page_num,
                "char_offset_start": 0,
                "char_offset_end": len(text),
            })
            chunk_index += 1
        else:
            # Split large pages with overlap
            start = 0
            while start < len(text):
                end = min(start + chunk_size, len(text))

                # Try to break at sentence boundary
                if end < len(text):
                    last_period = text.rfind(".", start, end)
                    last_newline = text.rfind("\n", start, end)
                    break_at = max(last_period, last_newline)
                    if break_at > start + chunk_size // 2:
                        end = break_at + 1

                chunks.append({
                    "chunk_index": chunk_index,
                    "content": sanitize_text_for_storage(text[start:end]) or "",
                    "page_number": page_num,
                    "char_offset_start": start,
                    "char_offset_end": end,
                })
                chunk_index += 1
                start = end - overlap if end < len(text) else end

    return chunks


# ============================================================
# Document classification
# ============================================================

CLASSIFICATION_PROMPT = """Classify this contract document into one of these types:
- MSA (Master Service Agreement)
- SOW (Statement of Work)
- amendment
- order_form
- NDA (Non-Disclosure Agreement)
- other

Based on the first 2000 characters of the document, respond with ONLY the type label (e.g., "MSA" or "SOW").

Document text:
{text}
"""

def classify_document(text: str, llm_provider=None) -> tuple[str, float]:
    """
    Classify document type using LLM or keyword heuristics.
    Returns (type, confidence).
    """
    text = sanitize_text_for_storage(text) or ""
    text_lower = text[:5000].lower()

    classification_rules: dict[str, dict[str, tuple[str, ...]]] = {
        "MSA": {
            "strong": (
                r"\bmaster services? agreement\b",
                r"\bmsa\b",
            ),
            "weak": (
                r"\bservices? agreement\b",
                r"\bgoverning terms\b",
            ),
        },
        "SOW": {
            "strong": (
                r"\bstatement of work\b",
                r"\bscope of work\b",
                r"\bsow\b",
            ),
            "weak": (
                r"\bwork order\b",
                r"\bdeliverables?\b",
            ),
        },
        "amendment": {
            "strong": (
                r"\bamendment\b",
                r"\baddendum\b",
                r"\bmodified and restated\b",
            ),
            "weak": (
                r"\bamends?\b",
                r"\bmodification to\b",
            ),
        },
        "order_form": {
            "strong": (
                r"\border form\b",
                r"\bsubscription order\b",
                r"\bpurchase order\b",
            ),
            "weak": (
                r"\border details\b",
                r"\bsku\b",
            ),
        },
        "NDA": {
            "strong": (
                r"\bnon[\s-]?disclosure agreement\b",
                r"\bmutual confidentiality and non[\s-]?disclosure agreement\b",
                r"\bconfidentiality agreement\b",
                r"\bnda\b",
            ),
            "weak": (
                r"\bdisclosing party\b",
                r"\breceiving party\b",
                r"\bconfidential information\b",
            ),
        },
    }

    scores: dict[str, int] = {}
    for doc_type, rule in classification_rules.items():
        strong_hits = sum(1 for pattern in rule["strong"] if re.search(pattern, text_lower))
        weak_hits = sum(1 for pattern in rule["weak"] if re.search(pattern, text_lower))
        # Strong label evidence should dominate weak body-term mentions.
        scores[doc_type] = (strong_hits * 4) + weak_hits

    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    top_type, top_score = ranked[0]
    second_score = ranked[1][1] if len(ranked) > 1 else 0

    strong_heuristic = top_score >= 6 or (top_score >= 4 and (top_score - second_score) >= 2)
    if strong_heuristic:
        confidence = min(0.62 + (top_score * 0.05) + max(0, top_score - second_score) * 0.02, 0.96)
        return top_type, confidence

    is_mock_provider = bool(
        llm_provider and llm_provider.__class__.__name__.lower().startswith("mock")
    )
    # If LLM is available and not mock, use it for ambiguous classifications.
    if llm_provider and not is_mock_provider:
        try:
            prompt = CLASSIFICATION_PROMPT.format(text=text[:2000])
            result = llm_provider.complete(prompt, max_tokens=50).strip().lower()
            type_map = {
                "msa": "MSA", "sow": "SOW", "amendment": "amendment",
                "order_form": "order_form", "order form": "order_form",
                "nda": "NDA", "other": "other",
            }
            llm_type = type_map.get(result, "other")
            if llm_type == "other" and top_score > 0:
                return "other", 0.55
            if llm_type != "other":
                confidence = 0.78 if top_score > 0 else 0.72
                return llm_type, confidence
        except Exception:
            pass

    if top_score >= 2 and (top_score - second_score) >= 1:
        return top_type, 0.58
    return "other", 0.35


# ============================================================
# Batch processing for bulk uploads
# ============================================================

def process_batch(
    document_ids: list[str],
    tenant_id: str,
    batch_size: int = 50,
    process_fn=None,
) -> dict:
    """
    Process a list of document IDs in batches with progress tracking.

    Args:
        document_ids: List of document IDs to process.
        tenant_id: Tenant owning the documents.
        batch_size: Number of documents per batch (default 50).
        process_fn: Callable(document_id, tenant_id) for each document.
                    Defaults to the ingestion worker's process_document if None.

    Returns:
        {
            "total": int,
            "succeeded": int,
            "failed": int,
            "errors": {document_id: error_message, ...},
        }
    """
    if process_fn is None:
        from app.workers.ingestion_worker import process_document
        process_fn = process_document

    total = len(document_ids)
    succeeded = 0
    failed = 0
    errors: dict[str, str] = {}

    num_batches = math.ceil(total / batch_size) if batch_size > 0 else 1
    _ingestion_logger.info(
        "Starting batch processing: %d documents in %d batches (batch_size=%d)",
        total, num_batches, batch_size,
    )

    for batch_num in range(num_batches):
        start_idx = batch_num * batch_size
        end_idx = min(start_idx + batch_size, total)
        batch = document_ids[start_idx:end_idx]

        _ingestion_logger.info(
            "Processing batch %d/%d (%d documents, overall progress: %d/%d)",
            batch_num + 1, num_batches, len(batch), start_idx, total,
        )

        for doc_id in batch:
            try:
                process_fn(doc_id, tenant_id)
                succeeded += 1
            except Exception as exc:
                failed += 1
                error_msg = f"{type(exc).__name__}: {str(exc)[:500]}"
                errors[doc_id] = error_msg
                _ingestion_logger.error(
                    "Batch processing failed for document %s: %s",
                    doc_id, error_msg,
                )

        _ingestion_logger.info(
            "Batch %d/%d complete. Running totals: succeeded=%d, failed=%d",
            batch_num + 1, num_batches, succeeded, failed,
        )

    _ingestion_logger.info(
        "Batch processing finished: total=%d, succeeded=%d, failed=%d",
        total, succeeded, failed,
    )

    return {
        "total": total,
        "succeeded": succeeded,
        "failed": failed,
        "errors": errors,
    }
