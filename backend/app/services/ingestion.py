"""Document ingestion pipeline - text extraction, OCR, chunking."""

import io
import math
import uuid
from typing import Optional

import fitz  # PyMuPDF

from app.core.config import get_settings

settings = get_settings()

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
        text = page.get_text("text").strip()

        ocr_applied = False
        if len(text) < 50:
            # Low text content - try OCR
            try:
                import pytesseract
                from PIL import Image

                pix = page.get_pixmap(dpi=300)
                img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                ocr_text = pytesseract.image_to_string(img)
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
        "full_text": "\n\n".join(full_text_parts),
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
        text = page["text"]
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
                    "content": text[start:end],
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
    text_lower = text[:5000].lower()

    # Quick keyword-based classification first
    keyword_scores = {
        "MSA": 0,
        "SOW": 0,
        "amendment": 0,
        "order_form": 0,
        "NDA": 0,
    }

    msa_keywords = ["master service agreement", "master services agreement", "msa"]
    sow_keywords = ["statement of work", "scope of work", "sow", "work order"]
    amendment_keywords = ["amendment", "addendum", "modification to"]
    order_keywords = ["order form", "purchase order", "subscription order"]
    nda_keywords = ["non-disclosure", "nondisclosure", "confidentiality agreement", "nda"]

    for kw in msa_keywords:
        if kw in text_lower:
            keyword_scores["MSA"] += 1
    for kw in sow_keywords:
        if kw in text_lower:
            keyword_scores["SOW"] += 1
    for kw in amendment_keywords:
        if kw in text_lower:
            keyword_scores["amendment"] += 1
    for kw in order_keywords:
        if kw in text_lower:
            keyword_scores["order_form"] += 1
    for kw in nda_keywords:
        if kw in text_lower:
            keyword_scores["NDA"] += 1

    max_score = max(keyword_scores.values())
    if max_score > 0:
        doc_type = max(keyword_scores, key=keyword_scores.get)
        confidence = min(0.6 + (max_score * 0.15), 0.95)
        return doc_type, confidence

    # If LLM is available, use it
    if llm_provider:
        try:
            prompt = CLASSIFICATION_PROMPT.format(text=text[:2000])
            result = llm_provider.complete(prompt, max_tokens=20).strip().lower()
            type_map = {
                "msa": "MSA", "sow": "SOW", "amendment": "amendment",
                "order_form": "order_form", "order form": "order_form",
                "nda": "NDA", "other": "other",
            }
            return type_map.get(result, "other"), 0.7
        except Exception:
            pass

    return "other", 0.3
