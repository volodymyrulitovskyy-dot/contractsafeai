"""Document upload endpoints - including bulk upload."""

import base64
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Query
from fastapi.concurrency import run_in_threadpool
from rq.exceptions import NoSuchJobError
from rq.job import Job
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
import structlog

from app.core.database import get_db
from app.core.config import get_settings
from app.core.roles import can_edit_contract, normalize_profile_role
from app.core.security import compute_file_hash
from app.core.storage import upload_file, ensure_bucket_exists
from app.core.redis import ingestion_queue, source_sync_queue, redis_client_bytes
from app.middleware.auth import get_current_user, CurrentUser
from app.models.contract import Contract
from app.models.document import ContractDocument
from app.schemas.search import BulkUploadResponse, UploadStatusResponse
from app.schemas.events import DocumentUploadedEvent
from app.schemas.source_sync import (
    SourceSyncRequest,
    SourceSyncStartResponse,
    SourceSyncStatusResponse,
)
from app.services.audit import log_audit_event
from app.services.event_bus import publish_pipeline_event
from app.services.ingestion import malware_scan, validate_file_type
from app.services.contract_access import (
    assert_contract_access_or_404,
    assert_contract_edit_access_or_403,
    get_visible_contract_ids_for_user,
)
from app.workers.ingestion_worker import process_document
from app.workers.source_sync_worker import process_source_sync

settings = get_settings()
router = APIRouter(prefix="/documents", tags=["documents"])
logger = structlog.get_logger()

INLINE_PENDING_STATUSES = {"queued", "uploaded"}
INLINE_ACTIVE_STATUSES = {
    "processing",
    "extracting_text",
    "classifying",
    "matching",
    "indexing",
    "extracting_fields",
}
EMBEDDED_STORAGE_KEY = "embedded://content"
EMBEDDED_CONTENT_PREFIX = "__RAW_PDF_BASE64__:"
# Stale timeout is set to 15 minutes to accommodate bulk uploads of up to 2400
# documents where individual document processing can take longer under load.
INLINE_STALE_TIMEOUT_MINUTES = 15


@router.post("/upload", response_model=BulkUploadResponse)
async def bulk_upload(
    files: list[UploadFile] = File(...),
    contract_id: str = Query(None, description="Attach to existing contract"),
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Upload 1-2400 PDF documents for processing.

    Supports bulk uploads of up to 2400 documents per request. Each document
    is validated, deduplicated, and queued for processing. Progress is logged
    for every 100 files during upload acceptance.
    """
    try:
        if not can_edit_contract(normalize_profile_role(current_user.role)):
            raise HTTPException(403, "Your role does not allow contract uploads")

        ingestion_mode = settings.INGESTION_MODE.strip().lower()
        if ingestion_mode not in {"queue", "inline"}:
            raise HTTPException(500, "Invalid INGESTION_MODE; expected 'queue' or 'inline'")

        if len(files) > settings.MAX_BULK_UPLOAD_COUNT:
            raise HTTPException(400, f"Maximum {settings.MAX_BULK_UPLOAD_COUNT} files per upload")

        if len(files) == 0:
            raise HTTPException(400, "No files provided")

        if ingestion_mode == "queue":
            ensure_bucket_exists()

        uploaded = []
        uploaded_count = 0
        skipped = 0
        queued_doc_ids: list[str] = []

        if contract_id:
            await assert_contract_edit_access_or_403(db, current_user, contract_id)

        for upload_file_obj in files:
            content = await upload_file_obj.read()

            is_safe, _ = malware_scan(content, upload_file_obj.filename)
            if not is_safe:
                skipped += 1
                continue

            mime_type = upload_file_obj.content_type or "application/octet-stream"
            is_valid_pdf, _ = validate_file_type(content, upload_file_obj.filename, mime_type)
            if not is_valid_pdf:
                skipped += 1
                continue

            # Compute hash for idempotency
            file_hash = compute_file_hash(content)

            # Check for duplicate
            result = await db.execute(
                select(ContractDocument).where(
                    ContractDocument.tenant_id == current_user.tenant_id,
                    ContractDocument.file_hash == file_hash,
                    ContractDocument.filename == upload_file_obj.filename,
                )
            )
            existing = result.scalar_one_or_none()
            if existing:
                skipped += 1
                uploaded.append(UploadStatusResponse(
                    document_id=existing.id,
                    filename=upload_file_obj.filename,
                    processing_status=existing.processing_status,
                    contract_id=existing.contract_id,
                    document_type=existing.document_type,
                ))
                continue

            storage_key = f"{current_user.tenant_id}/{file_hash}/{upload_file_obj.filename}"
            if ingestion_mode == "inline":
                # Serverless-safe inline mode: keep bytes in DB row until processed.
                resolved_storage_key = EMBEDDED_STORAGE_KEY
                embedded_raw_content = (
                    EMBEDDED_CONTENT_PREFIX + base64.b64encode(content).decode("ascii")
                )
            else:
                # Queue mode requires durable object storage.
                embedded_raw_content = None
                try:
                    resolved_storage_key = upload_file(storage_key, content, "application/pdf")
                except Exception as storage_exc:
                    raise HTTPException(
                        status_code=503,
                        detail=f"Storage unavailable for queued upload: {storage_exc}",
                    )

            # Create document record
            initial_status = "queued" if ingestion_mode == "inline" else "uploaded"
            doc = ContractDocument(
                tenant_id=current_user.tenant_id,
                contract_id=contract_id,
                filename=upload_file_obj.filename,
                file_hash=file_hash,
                file_size=len(content),
                mime_type="application/pdf",
                storage_key=resolved_storage_key,
                processing_status=initial_status,
                text_content=embedded_raw_content,
            )
            db.add(doc)
            await db.flush()

            await log_audit_event(
                db, current_user.tenant_id, current_user.user_id,
                "document_uploaded", "document", doc.id,
                {"filename": upload_file_obj.filename, "size": len(content), "hash": file_hash},
            )
            publish_pipeline_event(
                DocumentUploadedEvent(
                    tenant_id=current_user.tenant_id,
                    document_id=doc.id,
                    contract_id=contract_id,
                    filename=upload_file_obj.filename,
                    file_hash=file_hash,
                    file_size=len(content),
                )
            )

            if ingestion_mode == "queue":
                queued_doc_ids.append(doc.id)

            uploaded_count += 1
            uploaded.append(UploadStatusResponse(
                document_id=doc.id,
                filename=upload_file_obj.filename,
                processing_status=doc.processing_status,
                contract_id=contract_id,
                document_type=doc.document_type,
            ))

            # Progress tracking for bulk uploads
            files_processed = uploaded_count + skipped
            if files_processed % 100 == 0:
                logger.info(
                    "Bulk upload progress",
                    tenant_id=current_user.tenant_id,
                    files_accepted=uploaded_count,
                    files_skipped=skipped,
                    files_processed=files_processed,
                    total_files=len(files),
                )

        await db.commit()

        if ingestion_mode == "queue" and queued_doc_ids:
            queue_errors = []
            for doc_id in queued_doc_ids:
                try:
                    ingestion_queue.enqueue(
                        "app.workers.ingestion_worker.process_document",
                        doc_id,
                        current_user.tenant_id,
                        job_timeout=600,
                    )
                except Exception as exc:
                    queue_errors.append(f"{doc_id}: {exc}")

            if queue_errors:
                raise HTTPException(503, f"Ingestion queue unavailable: {'; '.join(queue_errors[:3])}")

        return BulkUploadResponse(
            uploaded=uploaded_count,
            skipped_duplicates=skipped,
            documents=uploaded,
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception(
            "Document upload failed",
            tenant_id=current_user.tenant_id,
            user_id=current_user.user_id,
            error=str(exc),
        )
        raise HTTPException(500, "Document upload failed due to an internal error")


@router.post("/process-next")
async def process_next_inline_document(
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """
    Process the next queued document for this tenant in inline mode.

    This creates a deterministic one-by-one processing queue without requiring a
    separate worker process in serverless environments.
    """
    ingestion_mode = settings.INGESTION_MODE.strip().lower()
    if ingestion_mode not in {"queue", "inline"}:
        raise HTTPException(500, "Invalid INGESTION_MODE; expected 'queue' or 'inline'")

    if ingestion_mode == "queue":
        return {
            "mode": "queue",
            "status": "managed_by_worker",
            "message": "Documents are processed by the ingestion worker queue.",
        }

    lock_key = f"inline_ingestion_lock:{current_user.tenant_id}"
    lock_acquired = False
    try:
        lock_acquired = bool(redis_client_bytes.set(lock_key, b"1", nx=True, ex=120))
    except Exception:
        # If Redis lock is unavailable, proceed best-effort to keep inline mode operational.
        lock_acquired = True

    if not lock_acquired:
        return {
            "mode": "inline",
            "status": "busy",
            "message": "Another document is currently being processed.",
        }

    try:
        stale_cutoff = datetime.now(timezone.utc) - timedelta(minutes=INLINE_STALE_TIMEOUT_MINUTES)
        stale_result = await db.execute(
            select(ContractDocument.id).where(
                ContractDocument.tenant_id == current_user.tenant_id,
                ContractDocument.processing_status.in_(INLINE_ACTIVE_STATUSES),
                ContractDocument.updated_at < stale_cutoff,
            )
        )
        stale_ids = [row[0] for row in stale_result.all()]
        if stale_ids:
            await db.execute(
                update(ContractDocument)
                .where(
                    ContractDocument.tenant_id == current_user.tenant_id,
                    ContractDocument.id.in_(stale_ids),
                )
                .values(
                    processing_status="failed",
                    processing_error=(
                        "Processing timed out and was auto-marked failed. "
                        "Please retry the document."
                    ),
                    updated_at=datetime.now(timezone.utc),
                )
            )
            await db.commit()

        active_result = await db.execute(
            select(ContractDocument.id).where(
                ContractDocument.tenant_id == current_user.tenant_id,
                ContractDocument.processing_status.in_(INLINE_ACTIVE_STATUSES),
            ).limit(1)
        )
        active_doc_id = active_result.scalar_one_or_none()
        if active_doc_id:
            return {
                "mode": "inline",
                "status": "busy",
                "message": "A document is already processing.",
                "document_id": active_doc_id,
            }

        next_result = await db.execute(
            select(ContractDocument).where(
                ContractDocument.tenant_id == current_user.tenant_id,
                ContractDocument.processing_status.in_(INLINE_PENDING_STATUSES),
            ).order_by(
                ContractDocument.created_at.asc()
            ).with_for_update(skip_locked=True).limit(1)
        )
        next_doc = next_result.scalar_one_or_none()
        if not next_doc:
            return {
                "mode": "inline",
                "status": "idle",
                "message": "No queued documents to process.",
            }

        next_doc.processing_status = "processing"
        next_doc.processing_error = None
        await db.commit()

        process_error: str | None = None
        try:
            await run_in_threadpool(process_document, next_doc.id, current_user.tenant_id)
        except Exception as exc:
            # Worker does best-effort failed-status persistence; keep this as a safety net.
            process_error = str(exc)

        status_result = await db.execute(
            select(
                ContractDocument.processing_status,
                ContractDocument.processing_error,
            ).where(
                ContractDocument.id == next_doc.id,
                ContractDocument.tenant_id == current_user.tenant_id,
            )
        )
        status_row = status_result.first()
        current_status = status_row.processing_status if status_row else "unknown"
        current_error = status_row.processing_error if status_row else None

        # Inline processing should never return while still active; mark failed to unblock queue.
        if current_status in INLINE_ACTIVE_STATUSES:
            forced_error = process_error or "Ingestion exited before completion. Please retry this document."
            await db.execute(
                update(ContractDocument)
                .where(
                    ContractDocument.id == next_doc.id,
                    ContractDocument.tenant_id == current_user.tenant_id,
                )
                .values(
                    processing_status="failed",
                    processing_error=forced_error,
                )
            )
            await db.commit()
            current_status = "failed"
            current_error = forced_error

        return {
            "mode": "inline",
            "status": "processed",
            "document_id": next_doc.id,
            "processing_status": current_status,
            "processing_error": current_error,
            "message": f"Processed {next_doc.filename}",
        }
    finally:
        if lock_acquired:
            try:
                redis_client_bytes.delete(lock_key)
            except Exception:
                pass


@router.post("/sync", response_model=SourceSyncStartResponse)
async def start_source_sync(
    request: SourceSyncRequest,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Start bulk source sync from Google Drive folder URL or server desktop path."""
    if not can_edit_contract(normalize_profile_role(current_user.role)):
        raise HTTPException(403, "Your role does not allow contract source sync")

    sync_mode = settings.SOURCE_SYNC_MODE.strip().lower()
    if sync_mode not in {"queue", "inline"}:
        raise HTTPException(500, "Invalid SOURCE_SYNC_MODE; expected 'queue' or 'inline'")

    if request.contract_id:
        await assert_contract_edit_access_or_403(db, current_user, request.contract_id)

    max_files = min(request.max_files, settings.SOURCE_SYNC_MAX_FILES)
    payload = {
        "tenant_id": current_user.tenant_id,
        "user_id": current_user.user_id,
        "source_type": request.source_type,
        "source": request.source,
        "recursive": request.recursive,
        "max_files": max_files,
        "contract_id": request.contract_id,
    }

    await log_audit_event(
        db=db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="source_sync_requested",
        resource_type="document_source",
        resource_id=request.source_type,
        details={
            "source_type": request.source_type,
            "source": request.source,
            "recursive": request.recursive,
            "max_files": max_files,
            "contract_id": request.contract_id,
            "mode": sync_mode,
        },
    )
    await db.commit()

    if sync_mode == "queue":
        try:
            job = source_sync_queue.enqueue(
                "app.workers.source_sync_worker.process_source_sync",
                payload,
                job_timeout=settings.SOURCE_SYNC_JOB_TIMEOUT_SECONDS,
                result_ttl=settings.SOURCE_SYNC_JOB_TTL_SECONDS,
                failure_ttl=settings.SOURCE_SYNC_JOB_TTL_SECONDS,
            )
            meta = dict(job.meta or {})
            meta.update(
                {
                    "tenant_id": current_user.tenant_id,
                    "source_type": request.source_type,
                    "source": request.source,
                    "progress_current": 0,
                    "progress_total": 0,
                    "status": "queued",
                    "message": "Queued source sync job",
                }
            )
            job.meta = meta
            job.save_meta()
        except Exception as exc:
            raise HTTPException(503, f"Source sync queue unavailable: {exc}")

        return SourceSyncStartResponse(
            mode="queue",
            status="queued",
            message="Source sync job queued",
            job_id=job.id,
        )

    try:
        result = await run_in_threadpool(process_source_sync, payload)
    except Exception as exc:
        raise HTTPException(500, f"Source sync failed: {exc}")

    return SourceSyncStartResponse(
        mode="inline",
        status="finished",
        message="Source sync completed",
        result=result,
    )


@router.get("/status", response_model=list[UploadStatusResponse])
async def get_processing_status(
    document_ids: str = Query(None, description="Comma-separated document IDs"),
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Get processing status for documents."""
    query = select(ContractDocument).where(
        ContractDocument.tenant_id == current_user.tenant_id,
    )

    if document_ids:
        ids = [id.strip() for id in document_ids.split(",")]
        query = query.where(ContractDocument.id.in_(ids))

    query = query.order_by(ContractDocument.created_at.desc()).limit(100)
    result = await db.execute(query)
    docs = result.scalars().all()

    contract_ids = [d.contract_id for d in docs if d.contract_id]
    if contract_ids:
        visible_contract_ids = await get_visible_contract_ids_for_user(
            db=db,
            current_user=current_user,
            candidate_contract_ids=contract_ids,
        )
        if visible_contract_ids is not None:
            docs = [
                d for d in docs
                if d.contract_id is None or d.contract_id in visible_contract_ids
            ]

    return [
        UploadStatusResponse(
            document_id=d.id,
            filename=d.filename,
            processing_status=d.processing_status,
            processing_error=d.processing_error,
            contract_id=d.contract_id,
            document_type=d.document_type,
        )
        for d in docs
    ]


@router.get("/sync/{job_id}", response_model=SourceSyncStatusResponse)
async def get_source_sync_status(
    job_id: str,
    current_user: CurrentUser = Depends(get_current_user),
):
    """Get source-sync job status by job ID."""
    try:
        job = Job.fetch(job_id, connection=redis_client_bytes)
    except NoSuchJobError:
        raise HTTPException(404, "Source sync job not found")
    except Exception as exc:
        raise HTTPException(503, f"Source sync status unavailable: {exc}")

    meta = dict(job.meta or {})
    if meta.get("tenant_id") != current_user.tenant_id:
        raise HTTPException(404, "Source sync job not found")

    rq_status = str(job.get_status(refresh=True))
    status = str(meta.get("status") or rq_status)
    if rq_status in {"failed", "finished", "started", "stopped", "canceled"}:
        if status in {"queued", "deferred", "scheduled"} or rq_status == "failed":
            status = rq_status

    result = meta.get("result")
    if result is None and status == "finished" and isinstance(job.result, dict):
        result = job.result

    progress_current = int(meta.get("progress_current") or 0)
    progress_total = int(meta.get("progress_total") or 0)
    if isinstance(result, dict):
        if progress_current == 0:
            progress_current = int(result.get("processed_files") or 0)
        if progress_total == 0:
            progress_total = int(result.get("discovered_files") or 0)

    error = meta.get("error")
    if not error and status == "failed":
        error = _parse_job_error(job.exc_info)

    return SourceSyncStatusResponse(
        job_id=job_id,
        status=status,
        source_type=meta.get("source_type"),
        source=meta.get("source"),
        progress_current=progress_current,
        progress_total=progress_total,
        message=meta.get("message"),
        error=error,
        started_at=meta.get("started_at"),
        updated_at=meta.get("updated_at"),
        finished_at=meta.get("finished_at"),
        result=result,
    )


def _parse_job_error(exc_info: str | None) -> str | None:
    if not exc_info:
        return None
    lines = [line.strip() for line in exc_info.splitlines() if line.strip()]
    return lines[-1][:500] if lines else None
