"""Document upload endpoints - including bulk upload."""

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Query
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.config import get_settings
from app.core.security import compute_file_hash
from app.core.storage import upload_file, ensure_bucket_exists
from app.core.redis import ingestion_queue
from app.middleware.auth import get_current_user, CurrentUser
from app.models.document import ContractDocument
from app.schemas.search import BulkUploadResponse, UploadStatusResponse
from app.services.audit import log_audit_event
from app.workers.ingestion_worker import process_document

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
