"""Ingestion worker - processes uploaded documents through the full pipeline."""

import json
import uuid
from datetime import datetime, timezone

import structlog
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import sync_engine
from app.core.storage import download_file
from app.models.document import ContractDocument
from app.models.chunk import DocumentChunk
from app.services.ingestion import (
    extract_text_from_pdf,
    chunk_document,
    classify_document,
)
from app.services.matching import match_document_to_contract, check_duplicate
from app.services.extraction import run_extraction, get_llm_provider
from app.services.embeddings import get_embedding_provider
from app.services.audit import log_audit_event_sync

settings = get_settings()
logger = structlog.get_logger()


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
    """
    with Session(sync_engine) as db:
        try:
            doc = db.query(ContractDocument).filter(
                ContractDocument.id == document_id,
                ContractDocument.tenant_id == tenant_id,
            ).first()

            if not doc:
                logger.error("Document not found", document_id=document_id)
                return

            logger.info("Starting ingestion", document_id=document_id, filename=doc.filename)

            # Stage 1: Download from S3
            _update_status(db, doc, "extracting_text")
            content = download_file(doc.storage_key)

            # Stage 2: Extract text
            extraction = extract_text_from_pdf(content)
            doc.text_content = extraction["full_text"]
            doc.page_count = extraction["page_count"]
            doc.ocr_applied = extraction["ocr_applied"]
            db.flush()

            if not extraction["full_text"].strip():
                _update_status(db, doc, "failed", "No text could be extracted from document")
                db.commit()
                return

            logger.info("Text extracted",
                        document_id=document_id,
                        pages=extraction["page_count"],
                        ocr=extraction["ocr_applied"])

            # Stage 3: Classify
            _update_status(db, doc, "classifying")
            llm = get_llm_provider()
            doc_type, confidence = classify_document(extraction["full_text"], llm)
            doc.document_type = doc_type
            doc.classification_confidence = confidence
            db.flush()

            logger.info("Document classified",
                        document_id=document_id,
                        type=doc_type,
                        confidence=confidence)

            # Stage 4: Match to contract
            _update_status(db, doc, "matching")
            # Quick extraction of parties for matching
            parties = _quick_party_extract(extraction["full_text"], llm)
            contract_id = match_document_to_contract(
                db, tenant_id, document_id, doc_type, parties, doc.filename
            )
            doc.contract_id = contract_id
            db.flush()

            logger.info("Contract matched",
                        document_id=document_id,
                        contract_id=contract_id)

            # Stage 5: Chunk and embed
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
                    content=chunk_data["content"],
                    page_number=chunk_data.get("page_number"),
                    char_offset_start=chunk_data.get("char_offset_start"),
                    char_offset_end=chunk_data.get("char_offset_end"),
                    embedding=embeddings[i] if embeddings[i] else None,
                    token_count=len(chunk_data["content"].split()),
                )
                db.add(chunk)

            db.flush()
            logger.info("Chunks created", document_id=document_id, count=len(chunks))

            # Stage 6: AI extraction
            _update_status(db, doc, "extracting_fields")
            extraction_result = run_extraction(
                db, document_id, contract_id, tenant_id, extraction["full_text"]
            )
            logger.info("Extraction complete",
                        document_id=document_id,
                        result=extraction_result.get("status"))

            # Stage 7: Mark complete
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
            logger.info("Ingestion complete", document_id=document_id)

        except Exception as e:
            logger.error("Ingestion failed", document_id=document_id, error=str(e))
            try:
                _update_status(db, doc, "failed", str(e))
                db.commit()
            except Exception:
                db.rollback()
            raise


def _update_status(db: Session, doc: ContractDocument, status: str, error: str = None):
    doc.processing_status = status
    doc.processing_error = error
    doc.updated_at = datetime.now(timezone.utc)
    db.flush()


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
