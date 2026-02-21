"""Document upload endpoints - including bulk upload."""

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Query
from fastapi.concurrency import run_in_threadpool
from rq.exceptions import NoSuchJobError
from rq.job import Job
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.config import get_settings
from app.core.security import compute_file_hash
from app.core.storage import upload_file, ensure_bucket_exists
from app.core.redis import ingestion_queue, source_sync_queue, redis_client_bytes
from app.middleware.auth import get_current_user, CurrentUser
from app.models.contract import Contract
from app.models.document import ContractDocument
from app.schemas.search import BulkUploadResponse, UploadStatusResponse
from app.schemas.source_sync import (
    SourceSyncRequest,
    SourceSyncStartResponse,
    SourceSyncStatusResponse,
)
from app.services.audit import log_audit_event
from app.workers.ingestion_worker import process_document
from app.workers.source_sync_worker import process_source_sync

settings = get_settings()
router = APIRouter(prefix="/documents", tags=["documents"])


@router.post("/upload", response_model=BulkUploadResponse)
async def bulk_upload(
    files: list[UploadFile] = File(...),
    contract_id: str = Query(None, description="Attach to existing contract"),
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Upload 1-100 PDF documents for processing."""
    ingestion_mode = settings.INGESTION_MODE.strip().lower()
    if ingestion_mode not in {"queue", "inline"}:
        raise HTTPException(500, "Invalid INGESTION_MODE; expected 'queue' or 'inline'")

    if len(files) > settings.MAX_BULK_UPLOAD_COUNT:
        raise HTTPException(400, f"Maximum {settings.MAX_BULK_UPLOAD_COUNT} files per upload")

    if len(files) == 0:
        raise HTTPException(400, "No files provided")

    ensure_bucket_exists()

    uploaded = []
    skipped = 0

    for upload_file_obj in files:
        # Validate file type
        if not upload_file_obj.filename.lower().endswith(".pdf"):
            continue

        content = await upload_file_obj.read()

        # File size check
        if len(content) > settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024:
            continue

        # Magic byte validation
        if not content[:4] == b"%PDF":
            continue

        # Compute hash for idempotency
        file_hash = compute_file_hash(content)

        # Check for duplicate
        result = await db.execute(
            select(ContractDocument).where(
                ContractDocument.tenant_id == current_user.tenant_id,
                ContractDocument.file_hash == file_hash,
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

        # Upload to S3
        storage_key = f"{current_user.tenant_id}/{file_hash}/{upload_file_obj.filename}"
        upload_file(storage_key, content, "application/pdf")

        # Create document record
        doc = ContractDocument(
            tenant_id=current_user.tenant_id,
            contract_id=contract_id,
            filename=upload_file_obj.filename,
            file_hash=file_hash,
            file_size=len(content),
            mime_type="application/pdf",
            storage_key=storage_key,
            processing_status="uploaded",
        )
        db.add(doc)
        await db.flush()

        await log_audit_event(
            db, current_user.tenant_id, current_user.user_id,
            "document_uploaded", "document", doc.id,
            {"filename": upload_file_obj.filename, "size": len(content), "hash": file_hash},
        )

        if ingestion_mode == "queue":
            try:
                ingestion_queue.enqueue(
                    "app.workers.ingestion_worker.process_document",
                    doc.id,
                    current_user.tenant_id,
                    job_timeout=600,
                )
            except Exception as exc:
                raise HTTPException(503, f"Ingestion queue unavailable: {exc}")
        else:
            # Persist before inline ingestion so the sync worker can read the record.
            await db.commit()
            try:
                await run_in_threadpool(process_document, doc.id, current_user.tenant_id)
            except Exception:
                # Worker code sets failure status on exceptions; keep request successful.
                pass
            await db.refresh(doc)

        uploaded.append(UploadStatusResponse(
            document_id=doc.id,
            filename=upload_file_obj.filename,
            processing_status=doc.processing_status,
            contract_id=contract_id,
            document_type=doc.document_type,
        ))

    return BulkUploadResponse(
        uploaded=len(uploaded) - skipped,
        skipped_duplicates=skipped,
        documents=uploaded,
    )


@router.post("/sync", response_model=SourceSyncStartResponse)
async def start_source_sync(
    request: SourceSyncRequest,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Start bulk source sync from Google Drive folder URL or server desktop path."""
    sync_mode = settings.SOURCE_SYNC_MODE.strip().lower()
    if sync_mode not in {"queue", "inline"}:
        raise HTTPException(500, "Invalid SOURCE_SYNC_MODE; expected 'queue' or 'inline'")

    if request.contract_id:
        contract_result = await db.execute(
            select(Contract.id).where(
                Contract.id == request.contract_id,
                Contract.tenant_id == current_user.tenant_id,
            )
        )
        if not contract_result.scalar_one_or_none():
            raise HTTPException(404, "Contract not found")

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
