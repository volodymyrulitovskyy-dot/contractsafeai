"""Ingestion worker - processes uploaded documents through the full pipeline."""

import base64
import json
import threading
import uuid
from datetime import datetime, timezone

import structlog
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import sync_engine
from app.core.storage import download_file
from app.core.text_safety import sanitize_text_for_storage
from app.models.document import ContractDocument
from app.models.chunk import DocumentChunk
from app.schemas.events import (
    ContractMatchedEvent,
    DocumentClassifiedEvent,
    IndexUpdatedEvent,
    TextExtractedEvent,
)
from app.services.ingestion import (
    malware_scan,
    validate_file_type,
    extract_text_from_pdf,
    extract_text_from_pdf_streamed,
    chunk_document,
    classify_document,
)
from app.services.matching import match_document_to_contract, check_duplicate
from app.services.extraction import run_extraction, get_llm_provider
from app.services.embeddings import get_embedding_provider
from app.services.audit import log_audit_event_sync
from app.services.event_bus import publish_pipeline_event

settings = get_settings()
logger = structlog.get_logger()
EMBEDDED_STORAGE_KEY = "embedded://content"
EMBEDDED_CONTENT_PREFIX = "__RAW_PDF_BASE64__:"

# Rate limiting for LLM API calls during bulk processing.
# Limits to MAX_CONCURRENT_LLM_CALLS concurrent LLM operations to avoid
# hitting provider rate limits when processing 2400+ documents.
MAX_CONCURRENT_LLM_CALLS = 10
_llm_semaphore = threading.Semaphore(MAX_CONCURRENT_LLM_CALLS)

# Progress tracking for bulk uploads
_documents_processed_count = 0
_documents_processed_lock = threading.Lock()
PROGRESS_LOG_INTERVAL = 10


def _should_use_existing_text_fallback(doc: ContractDocument, error: Exception) -> bool:
    """Detect when a reprocessing run can safely use already extracted text."""
    if doc.storage_key != EMBEDDED_STORAGE_KEY:
        return False
    message = str(error or "").strip().lower()
    if "embedded upload content is missing" not in message:
        return False
    existing_text = (doc.text_content or "").strip()
    if not existing_text:
        return False
    if existing_text.startswith(EMBEDDED_CONTENT_PREFIX):
        # Raw payload exists but failed to decode/read for another reason.
        return False
    return True


def _build_extraction_from_existing_text(doc: ContractDocument) -> dict:
    """Build an extraction payload when only normalized text is available."""
    existing_text = (sanitize_text_for_storage(doc.text_content) or "").strip()
    if not existing_text or existing_text.startswith(EMBEDDED_CONTENT_PREFIX):
        raise ValueError("Embedded upload content is missing")

    page_count = doc.page_count if isinstance(doc.page_count, int) and doc.page_count > 0 else 1
    pages = [
        {
            "page_number": 1,
            "text": existing_text,
            "ocr_applied": bool(doc.ocr_applied),
        }
    ]
    return {
        "full_text": existing_text,
        "pages": pages,
        "page_count": page_count,
        "ocr_applied": bool(doc.ocr_applied),
    }


def process_document(document_id: str, tenant_id: str):
    """
    Full ingestion pipeline for a single document.

    Pipeline stages:
    1. Download from S3
    2. Extract text + OCR fallback
    3. Classify document type
    4. Match to existing contract or create new
    5. Chunk + embed
    6. Run AI extraction
    7. Index for search

    Each stage has individual error recovery: if a stage fails, the document
    is marked as failed with a specific error message indicating which stage
    failed and why, rather than a generic failure message.
    """
    current_stage = "initialization"
    with Session(sync_engine) as db:
        doc: ContractDocument | None = None
        try:
            doc = db.query(ContractDocument).filter(
                ContractDocument.id == document_id,
                ContractDocument.tenant_id == tenant_id,
            ).first()

            if not doc:
                logger.error("Document not found", document_id=document_id)
                return

            logger.info("Starting ingestion", document_id=document_id, filename=doc.filename)

            # Stage 1: Retrieve source bytes (S3/Redis fallback or embedded inline payload)
            current_stage = "download"
            _update_status(db, doc, "extracting_text")
            extraction = None
            try:
                content = _load_document_bytes(doc)
            except ValueError as load_error:
                if _should_use_existing_text_fallback(doc, load_error):
                    extraction = _build_extraction_from_existing_text(doc)
                    logger.warning(
                        "Falling back to existing extracted text for reprocessing",
                        document_id=document_id,
                        reason=str(load_error),
                    )
                else:
                    raise

            current_stage = "validation"
            if extraction is None:
                is_safe, safe_msg = malware_scan(content, doc.filename)
                if not is_safe:
                    _update_status(db, doc, "failed", f"Malware/size validation failed: {safe_msg}")
                    db.commit()
                    return
                is_valid_pdf, validation_msg = validate_file_type(content, doc.filename, doc.mime_type)
                if not is_valid_pdf:
                    _update_status(db, doc, "failed", f"File validation failed: {validation_msg}")
                    db.commit()
                    return

                # Stage 2: Extract text (use streamed extraction for large PDFs)
                current_stage = "text_extraction"
                extraction = extract_text_from_pdf_streamed(content)

            doc.text_content = sanitize_text_for_storage(extraction["full_text"])
            doc.page_count = extraction["page_count"]
            doc.ocr_applied = extraction["ocr_applied"]
            db.flush()
            publish_pipeline_event(
                TextExtractedEvent(
                    tenant_id=tenant_id,
                    document_id=document_id,
                    contract_id=doc.contract_id,
                    page_count=extraction["page_count"],
                    ocr_applied=extraction["ocr_applied"],
                    char_count=len(extraction["full_text"]),
                )
            )

            if not extraction["full_text"].strip():
                _update_status(db, doc, "failed", "No text could be extracted from document")
                db.commit()
                return

            logger.info("Text extracted",
                        document_id=document_id,
                        pages=extraction["page_count"],
                        ocr=extraction["ocr_applied"])

            # Stage 3: Classify (rate-limited LLM call)
            current_stage = "classification"
            _update_status(db, doc, "classifying")
            with _llm_semaphore:
                llm = get_llm_provider()
                doc_type, confidence = classify_document(extraction["full_text"], llm)
            doc.document_type = doc_type
            doc.classification_confidence = confidence
            db.flush()
            publish_pipeline_event(
                DocumentClassifiedEvent(
                    tenant_id=tenant_id,
                    document_id=document_id,
                    contract_id=doc.contract_id,
                    document_type=doc_type,
                    confidence=confidence,
                )
            )

            logger.info("Document classified",
                        document_id=document_id,
                        type=doc_type,
                        confidence=confidence)

            # Stage 4: Match to contract (rate-limited LLM call for party extraction)
            current_stage = "matching"
            _update_status(db, doc, "matching")
            with _llm_semaphore:
                parties = _quick_party_extract(extraction["full_text"], llm)
            contract_id = match_document_to_contract(
                db, tenant_id, document_id, doc_type, parties, doc.filename
            )
            doc.contract_id = contract_id
            db.flush()
            publish_pipeline_event(
                ContractMatchedEvent(
                    tenant_id=tenant_id,
                    document_id=document_id,
                    contract_id=contract_id,
                    matched_contract_id=contract_id,
                )
            )

            logger.info("Contract matched",
                        document_id=document_id,
                        contract_id=contract_id)

            # Stage 5: Chunk and embed
            current_stage = "chunking_and_embedding"
            _update_status(db, doc, "indexing")
            chunks = chunk_document(extraction["pages"])

            embedding_provider = get_embedding_provider()
            chunk_texts = [c["content"] for c in chunks]

            # Batch embed
            try:
                embeddings = embedding_provider.embed_batch(chunk_texts)
            except Exception as e:
                logger.warning("Embedding failed, storing chunks without vectors", error=str(e))
                embeddings = [None] * len(chunks)

            for i, chunk_data in enumerate(chunks):
                chunk = DocumentChunk(
                    tenant_id=tenant_id,
                    document_id=document_id,
                    contract_id=contract_id,
                    chunk_index=chunk_data["chunk_index"],
                    content=sanitize_text_for_storage(chunk_data["content"]) or "",
                    page_number=chunk_data.get("page_number"),
                    char_offset_start=chunk_data.get("char_offset_start"),
                    char_offset_end=chunk_data.get("char_offset_end"),
                    embedding=embeddings[i] if embeddings[i] else None,
                    token_count=len(chunk_data["content"].split()),
                )
                db.add(chunk)

            db.flush()
            publish_pipeline_event(
                IndexUpdatedEvent(
                    tenant_id=tenant_id,
                    document_id=document_id,
                    contract_id=contract_id,
                    chunk_count=len(chunks),
                    embedding_count=sum(1 for emb in embeddings if emb is not None),
                )
            )
            logger.info("Chunks created", document_id=document_id, count=len(chunks))

            # Stage 6: AI extraction (rate-limited LLM call)
            current_stage = "ai_extraction"
            _update_status(db, doc, "extracting_fields")
            with _llm_semaphore:
                extraction_result = run_extraction(
                    db, document_id, contract_id, tenant_id, extraction["full_text"]
                )
            logger.info("Extraction complete",
                        document_id=document_id,
                        result=extraction_result.get("status"))

            # Stage 7: Mark complete
            current_stage = "finalization"
            _update_status(db, doc, "completed")

            log_audit_event_sync(
                db, tenant_id, None, "document_processed",
                "document", document_id,
                {
                    "pages": extraction["page_count"],
                    "ocr": extraction["ocr_applied"],
                    "doc_type": doc_type,
                    "contract_id": contract_id,
                    "extraction_status": extraction_result.get("status"),
                },
            )

            db.commit()

            # Progress logging for bulk uploads
            global _documents_processed_count
            with _documents_processed_lock:
                _documents_processed_count += 1
                count = _documents_processed_count
            if count % PROGRESS_LOG_INTERVAL == 0:
                logger.info(
                    "Bulk processing progress",
                    documents_processed=count,
                    latest_document_id=document_id,
                )

            logger.info("Ingestion complete", document_id=document_id)

        except Exception as e:
            stage_error = (
                f"Ingestion failed at stage '{current_stage}': "
                f"{type(e).__name__}: {str(e)}"
            )
            logger.exception(
                "Ingestion failed",
                document_id=document_id,
                stage=current_stage,
                error=str(e),
            )
            try:
                db.rollback()
            except Exception:
                pass

            _persist_failed_status(document_id, tenant_id, stage_error)
            raise


def _update_status(db: Session, doc: ContractDocument, status: str, error: str = None):
    doc.processing_status = status
    doc.processing_error = sanitize_text_for_storage(error)
    doc.updated_at = datetime.now(timezone.utc)
    db.flush()


def _persist_failed_status(document_id: str, tenant_id: str, error: str):
    """Best-effort fallback status update using a fresh DB session."""
    try:
        with Session(sync_engine) as fallback_db:
            failed_doc = fallback_db.query(ContractDocument).filter(
                ContractDocument.id == document_id,
                ContractDocument.tenant_id == tenant_id,
            ).first()
            if not failed_doc:
                return

            failed_doc.processing_status = "failed"
            sanitized_error = sanitize_text_for_storage(error or "Unknown ingestion failure") or "Unknown ingestion failure"
            failed_doc.processing_error = sanitized_error[:4000]
            failed_doc.updated_at = datetime.now(timezone.utc)
            fallback_db.commit()
    except Exception as fallback_exc:
        logger.error(
            "Unable to persist failed ingestion status",
            document_id=document_id,
            tenant_id=tenant_id,
            error=str(fallback_exc),
        )


def _load_document_bytes(doc: ContractDocument) -> bytes:
    if doc.storage_key == EMBEDDED_STORAGE_KEY:
        raw = doc.text_content or ""
        if not raw.startswith(EMBEDDED_CONTENT_PREFIX):
            raise ValueError("Embedded upload content is missing")
        encoded = raw[len(EMBEDDED_CONTENT_PREFIX):]
        try:
            return base64.b64decode(encoded)
        except Exception as exc:
            raise ValueError(f"Embedded upload content is invalid: {exc}") from exc

    return download_file(doc.storage_key)


def _quick_party_extract(text: str, llm) -> dict:
    """Quick extraction of party names for matching."""
    prompt = (
        "Extract the two main party names from this contract. "
        "Return ONLY a JSON object like: {\"party_a\": \"Name\", \"party_b\": \"Name\"}\n\n"
        f"Text (first 2000 chars):\n{text[:2000]}"
    )
    try:
        result = llm.complete(prompt, max_tokens=100)
        clean = result.strip()
        if clean.startswith("```"):
            clean = clean.split("\n", 1)[1]
            if clean.endswith("```"):
                clean = clean[:-3]
        return json.loads(clean.strip())
    except Exception:
        return {}
