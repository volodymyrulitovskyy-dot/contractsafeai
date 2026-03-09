"""Bulk source-sync worker for Google Drive and desktop/server folders."""

from __future__ import annotations

import io
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import parse_qs, urlparse

import structlog
from rq import get_current_job
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import sync_engine
from app.core.redis import ingestion_queue
from app.core.security import compute_file_hash
from app.core.storage import ensure_bucket_exists, upload_file
from app.models.document import ContractDocument
from app.schemas.events import DocumentUploadedEvent
from app.services.audit import log_audit_event_sync
from app.services.event_bus import publish_pipeline_event
from app.services.ingestion import malware_scan, validate_file_type
from app.workers.ingestion_worker import process_document

settings = get_settings()
logger = structlog.get_logger()

GOOGLE_DRIVE_FOLDER_MIME = "application/vnd.google-apps.folder"


def process_source_sync(payload: dict[str, Any]) -> dict[str, Any]:
    """
    Execute bulk sync from a source and create ContractDocument records.

    Payload keys:
      - tenant_id (str)
      - user_id (str | None)
      - source_type ("google_drive" | "desktop_path")
      - source (str)
      - recursive (bool)
      - max_files (int)
      - contract_id (str | None)
    """
    tenant_id = payload["tenant_id"]
    source_type = payload["source_type"]
    source = payload["source"]
    recursive = bool(payload.get("recursive", True))
    max_files = int(payload.get("max_files", 1000))
    contract_id = payload.get("contract_id")
    user_id = payload.get("user_id")

    summary: dict[str, Any] = {
        "discovered_files": 0,
        "processed_files": 0,
        "uploaded_files": 0,
        "queued_for_ingestion": 0,
        "skipped_duplicates": 0,
        "failed_files": 0,
        "failed_items": [],
    }

    job = get_current_job()
    _update_job_meta(
        job,
        status="started",
        tenant_id=tenant_id,
        source_type=source_type,
        source=source,
        started_at=_now_iso(),
        progress_current=0,
        progress_total=0,
        message="Preparing source sync job",
    )

    try:
        ensure_bucket_exists()
        with Session(sync_engine) as db:
            log_audit_event_sync(
                db,
                tenant_id=tenant_id,
                user_id=user_id,
                action="source_sync_started",
                resource_type="document_source",
                resource_id=source_type,
                details={
                    "source_type": source_type,
                    "source": source,
                    "recursive": recursive,
                    "max_files": max_files,
                    "contract_id": contract_id,
                },
            )
            db.commit()

            if source_type == "google_drive":
                _sync_google_drive(
                    db=db,
                    tenant_id=tenant_id,
                    contract_id=contract_id,
                    source=source,
                    recursive=recursive,
                    max_files=max_files,
                    summary=summary,
                    job=job,
                )
            elif source_type == "desktop_path":
                _sync_desktop_path(
                    db=db,
                    tenant_id=tenant_id,
                    contract_id=contract_id,
                    source=source,
                    recursive=recursive,
                    max_files=max_files,
                    summary=summary,
                    job=job,
                )
            else:
                raise ValueError("Unsupported source_type")

            log_audit_event_sync(
                db,
                tenant_id=tenant_id,
                user_id=user_id,
                action="source_sync_completed",
                resource_type="document_source",
                resource_id=source_type,
                details=summary,
            )
            db.commit()

        _update_job_meta(
            job,
            status="finished",
            finished_at=_now_iso(),
            progress_current=summary["processed_files"],
            progress_total=summary["discovered_files"],
            message="Source sync completed",
            result=summary,
        )
        logger.info("Source sync completed", tenant_id=tenant_id, summary=summary)
        return summary
    except Exception as exc:
        _update_job_meta(
            job,
            status="failed",
            finished_at=_now_iso(),
            error=str(exc),
            message="Source sync failed",
            result=summary,
        )
        logger.exception("Source sync failed", tenant_id=tenant_id, error=str(exc))
        raise


def _sync_google_drive(
    db: Session,
    tenant_id: str,
    contract_id: str | None,
    source: str,
    recursive: bool,
    max_files: int,
    summary: dict[str, Any],
    job,
):
    drive = _build_google_drive_client()
    folder_id = _extract_google_drive_folder_id(source)
    files = _list_google_drive_pdfs(drive, folder_id, recursive, max_files)

    summary["discovered_files"] = len(files)
    _update_job_meta(
        job,
        progress_total=len(files),
        message=f"Discovered {len(files)} PDF file(s) in Google Drive",
    )

    for index, item in enumerate(files, start=1):
        filename = item.get("name") or item.get("id") or f"google-drive-{index}.pdf"
        _update_job_meta(
            job,
            progress_current=index - 1,
            message=f"Processing: {filename}",
        )
        try:
            size = _safe_int(item.get("size"), 0)
            if size > settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024:
                raise ValueError(f"File exceeds {settings.MAX_UPLOAD_SIZE_MB}MB limit")

            content = _download_google_drive_file(drive, item["id"])
            safe, safe_msg = malware_scan(content, filename)
            if not safe:
                raise ValueError(safe_msg)
            valid, validation_msg = validate_file_type(content, filename, item.get("mimeType") or "application/pdf")
            if not valid:
                raise ValueError(validation_msg)

            _store_and_dispatch_document(
                db=db,
                tenant_id=tenant_id,
                contract_id=contract_id,
                filename=filename,
                content=content,
                summary=summary,
            )
        except Exception as exc:
            db.rollback()
            summary["failed_files"] += 1
            _append_failed_item(summary, f"{filename}: {exc}")
            logger.warning(
                "Google Drive file sync failed",
                tenant_id=tenant_id,
                filename=filename,
                error=str(exc),
            )
        finally:
            summary["processed_files"] = index
            _update_job_meta(
                job,
                progress_current=index,
                uploaded_files=summary["uploaded_files"],
                skipped_duplicates=summary["skipped_duplicates"],
                failed_files=summary["failed_files"],
            )


def _sync_desktop_path(
    db: Session,
    tenant_id: str,
    contract_id: str | None,
    source: str,
    recursive: bool,
    max_files: int,
    summary: dict[str, Any],
    job,
):
    folder = Path(source).expanduser()
    if not folder.exists():
        raise ValueError("Desktop path does not exist")
    if not folder.is_dir():
        raise ValueError("Desktop path must be a directory")
    if not _is_path_allowed(folder):
        raise ValueError("Desktop path is not allowed by DESKTOP_SYNC_ALLOWED_ROOTS")

    files = list(_iter_desktop_pdfs(folder, recursive, max_files))
    summary["discovered_files"] = len(files)
    _update_job_meta(
        job,
        progress_total=len(files),
        message=f"Discovered {len(files)} PDF file(s) in desktop path",
    )

    for index, file_path in enumerate(files, start=1):
        _update_job_meta(
            job,
            progress_current=index - 1,
            message=f"Processing: {file_path.name}",
        )
        try:
            content = file_path.read_bytes()
            safe, safe_msg = malware_scan(content, file_path.name)
            if not safe:
                raise ValueError(safe_msg)
            valid, validation_msg = validate_file_type(content, file_path.name, "application/pdf")
            if not valid:
                raise ValueError(validation_msg)

            _store_and_dispatch_document(
                db=db,
                tenant_id=tenant_id,
                contract_id=contract_id,
                filename=file_path.name,
                content=content,
                summary=summary,
            )
        except Exception as exc:
            db.rollback()
            summary["failed_files"] += 1
            _append_failed_item(summary, f"{file_path}: {exc}")
            logger.warning(
                "Desktop file sync failed",
                tenant_id=tenant_id,
                path=str(file_path),
                error=str(exc),
            )
        finally:
            summary["processed_files"] = index
            _update_job_meta(
                job,
                progress_current=index,
                uploaded_files=summary["uploaded_files"],
                skipped_duplicates=summary["skipped_duplicates"],
                failed_files=summary["failed_files"],
            )


def _store_and_dispatch_document(
    db: Session,
    tenant_id: str,
    contract_id: str | None,
    filename: str,
    content: bytes,
    summary: dict[str, Any],
):
    file_hash = compute_file_hash(content)
    safe_filename = _sanitize_filename(filename)
    existing = db.execute(
        select(ContractDocument).where(
            ContractDocument.tenant_id == tenant_id,
            ContractDocument.file_hash == file_hash,
            ContractDocument.filename == safe_filename,
        )
    ).scalar_one_or_none()

    if existing:
        summary["skipped_duplicates"] += 1
        return

    storage_key = f"{tenant_id}/source-sync/{file_hash}/{safe_filename}"
    resolved_storage_key = upload_file(storage_key, content, "application/pdf")

    doc = ContractDocument(
        tenant_id=tenant_id,
        contract_id=contract_id,
        filename=safe_filename,
        file_hash=file_hash,
        file_size=len(content),
        mime_type="application/pdf",
        storage_key=resolved_storage_key,
        processing_status="uploaded",
    )
    db.add(doc)
    db.commit()
    summary["uploaded_files"] += 1
    publish_pipeline_event(
        DocumentUploadedEvent(
            tenant_id=tenant_id,
            document_id=doc.id,
            contract_id=contract_id,
            filename=safe_filename,
            file_hash=file_hash,
            file_size=len(content),
        )
    )

    if settings.INGESTION_MODE == "queue":
        try:
            ingestion_queue.enqueue(
                "app.workers.ingestion_worker.process_document",
                doc.id,
                tenant_id,
                job_timeout=600,
            )
        except Exception as exc:
            doc.processing_status = "failed"
            doc.processing_error = f"Ingestion queue unavailable: {exc}"
            doc.updated_at = datetime.now(timezone.utc)
            db.commit()
            raise RuntimeError(f"Ingestion queue unavailable: {exc}") from exc
        summary["queued_for_ingestion"] += 1
    else:
        try:
            process_document(doc.id, tenant_id)
        except Exception as exc:
            raise RuntimeError(f"Inline ingestion failed: {exc}") from exc
        summary["queued_for_ingestion"] += 1


def _sanitize_filename(filename: str) -> str:
    cleaned = Path(filename).name.strip() or "document.pdf"
    cleaned = cleaned.replace("\\", "_").replace("/", "_")
    return cleaned[:500]


def _is_path_allowed(folder: Path) -> bool:
    if settings.DESKTOP_SYNC_ALLOW_ANY_PATH:
        return True

    roots = [Path(root.strip()).expanduser() for root in settings.DESKTOP_SYNC_ALLOWED_ROOTS.split(",") if root.strip()]
    if not roots:
        return False

    resolved_folder = folder.resolve()
    for root in roots:
        try:
            resolved_folder.relative_to(root.resolve())
            return True
        except Exception:
            continue
    return False


def _iter_desktop_pdfs(folder: Path, recursive: bool, max_files: int) -> Iterable[Path]:
    matcher = folder.rglob("*.pdf") if recursive else folder.glob("*.pdf")
    count = 0
    for file_path in matcher:
        if file_path.is_file():
            yield file_path
            count += 1
            if count >= max_files:
                return


def _build_google_drive_client():
    try:
        from google.oauth2 import service_account
        from googleapiclient.discovery import build
    except ImportError as exc:
        raise RuntimeError(
            "Google Drive dependencies are missing. Install google-api-python-client and google-auth."
        ) from exc

    if not settings.GOOGLE_SERVICE_ACCOUNT_JSON:
        raise ValueError("GOOGLE_SERVICE_ACCOUNT_JSON is required for google_drive sync")

    raw = settings.GOOGLE_SERVICE_ACCOUNT_JSON.strip()
    if raw.startswith("{"):
        info = json.loads(raw)
        creds = service_account.Credentials.from_service_account_info(
            info,
            scopes=["https://www.googleapis.com/auth/drive.readonly"],
        )
    else:
        key_path = Path(raw).expanduser()
        if not key_path.exists():
            raise ValueError("GOOGLE_SERVICE_ACCOUNT_JSON must be JSON or a valid file path")
        creds = service_account.Credentials.from_service_account_file(
            str(key_path),
            scopes=["https://www.googleapis.com/auth/drive.readonly"],
        )

    return build("drive", "v3", credentials=creds, cache_discovery=False)


def _extract_google_drive_folder_id(source: str) -> str:
    value = source.strip()
    if re.fullmatch(r"[A-Za-z0-9_-]{10,}", value):
        return value

    parsed = urlparse(value)
    if "drive.google.com" not in parsed.netloc:
        raise ValueError("Google Drive source must be a folder URL or folder ID")

    path_match = re.search(r"/folders/([A-Za-z0-9_-]+)", parsed.path)
    if path_match:
        return path_match.group(1)

    query_id = parse_qs(parsed.query).get("id", [])
    if query_id:
        return query_id[0]

    raise ValueError("Could not extract Google Drive folder ID from URL")


def _list_google_drive_pdfs(drive, folder_id: str, recursive: bool, max_files: int) -> list[dict[str, Any]]:
    files: list[dict[str, Any]] = []
    folders_to_scan = [folder_id]
    seen = set()

    while folders_to_scan:
        if len(files) >= max_files:
            return files[:max_files]
        current = folders_to_scan.pop(0)
        if current in seen:
            continue
        seen.add(current)

        files.extend(_drive_list_files(
            drive=drive,
            query=(
                f"'{current}' in parents and trashed = false and "
                "mimeType = 'application/pdf'"
            ),
            limit=max_files - len(files),
        ))

        if len(files) >= max_files:
            return files[:max_files]

        if recursive:
            subfolders = _drive_list_files(
                drive=drive,
                query=(
                    f"'{current}' in parents and trashed = false and "
                    f"mimeType = '{GOOGLE_DRIVE_FOLDER_MIME}'"
                ),
                limit=max_files,
                fields="nextPageToken, files(id,name,mimeType)",
            )
            folders_to_scan.extend([folder["id"] for folder in subfolders if folder.get("id")])

    return files[:max_files]


def _drive_list_files(drive, query: str, limit: int, fields: str = "nextPageToken, files(id,name,size,mimeType)") -> list[dict[str, Any]]:
    if limit <= 0:
        return []
    result: list[dict[str, Any]] = []
    page_token = None

    while True:
        remaining = max(limit - len(result), 1)
        response = (
            drive.files()
            .list(
                q=query,
                pageSize=min(remaining, 1000),
                fields=fields,
                supportsAllDrives=True,
                includeItemsFromAllDrives=True,
                pageToken=page_token,
            )
            .execute()
        )
        result.extend(response.get("files", []))
        if len(result) >= limit:
            return result[:limit]

        page_token = response.get("nextPageToken")
        if not page_token:
            return result


def _download_google_drive_file(drive, file_id: str) -> bytes:
    from googleapiclient.http import MediaIoBaseDownload

    request = drive.files().get_media(fileId=file_id, supportsAllDrives=True)
    handle = io.BytesIO()
    downloader = MediaIoBaseDownload(handle, request, chunksize=4 * 1024 * 1024)
    done = False
    while not done:
        _, done = downloader.next_chunk()
    return handle.getvalue()


def _safe_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except Exception:
        return default


def _append_failed_item(summary: dict[str, Any], item: str):
    # Keep payload size bounded for Redis metadata/status responses.
    if len(summary["failed_items"]) < 100:
        summary["failed_items"].append(item[:300])


def _update_job_meta(job, **values):
    if job is None:
        return
    meta = dict(job.meta or {})
    meta.update(values)
    meta["updated_at"] = _now_iso()
    job.meta = meta
    job.save_meta()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
