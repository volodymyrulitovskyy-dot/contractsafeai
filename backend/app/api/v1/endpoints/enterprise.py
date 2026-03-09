"""Enterprise feature endpoints - graph, playbook, diff, calendar, dashboards, anomaly, export."""

from datetime import date
from collections import defaultdict
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.core.database import get_db
from app.core.placeholder_data import (
    is_placeholder_contract_name,
    is_placeholder_customer,
    is_placeholder_payment_terms,
    is_placeholder_total_value,
    pick_first_non_placeholder,
)
from app.middleware.auth import get_current_user, require_role, CurrentUser
from app.models.clause import ClausePlaybook, ClauseLibrary, LegalHold
from app.models.contract import Contract
from app.models.document import ContractDocument
from app.services.graph import get_contract_graph
from app.services.playbook import check_contract_compliance, compute_deviation_score
from app.services.diff_engine import compute_document_diff, generate_change_summary
from app.services.calendar import (
    get_obligation_calendar,
    check_and_escalate,
    export_obligations_csv,
    ensure_obligation_tracker_table_async,
)
from app.services.dashboard import get_renewal_dashboard, get_spend_dashboard, get_revenue_dashboard
from app.services.anomaly import detect_anomalies, run_integrity_checks
from app.services.audit import log_audit_event
from app.services.contract_access import (
    assert_contract_access_or_404,
    assert_contract_edit_access_or_403,
    get_visible_contract_ids_for_user,
)

router = APIRouter(tags=["enterprise"])
settings = get_settings()

CALENDAR_STATUS_VALUES = {"active", "pending", "completed", "overdue", "escalated", "paused"}
ACTIVE_DOCUMENT_PROCESSING_STATUSES = {
    "processing",
    "extracting_text",
    "classifying",
    "matching",
    "indexing",
    "extracting_fields",
}


class CalendarObligationUpdateRequest(BaseModel):
    title: Optional[str] = Field(default=None, max_length=500)
    description: Optional[str] = Field(default=None, max_length=4000)
    obligated_party: Optional[str] = Field(default=None, max_length=500)
    obligation_type: Optional[str] = Field(default=None, max_length=50)
    due_date: Optional[date] = None
    recurring: Optional[bool] = None
    frequency: Optional[str] = Field(default=None, max_length=30)
    status: Optional[str] = Field(default=None, max_length=20)
    responsible_user_id: Optional[str] = Field(default=None, max_length=36)
    reminder_date: Optional[date] = None
    notes: Optional[str] = Field(default=None, max_length=4000)


# ─── Contract Graph ──────────────────────────────────────────

@router.get("/contracts/{contract_id}/graph")
async def contract_graph(
    contract_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Get contract relationship graph."""
    await assert_contract_access_or_404(db, current_user, contract_id)
    return await get_contract_graph(db, current_user.tenant_id, contract_id)


# ─── Clause Playbook ─────────────────────────────────────────

@router.get("/playbook")
async def list_playbook(
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """List all playbook entries for the tenant."""
    result = await db.execute(
        select(ClausePlaybook).where(
            ClausePlaybook.tenant_id == current_user.tenant_id,
            ClausePlaybook.is_active == True,
        )
    )
    entries = result.scalars().all()
    return [
        {
            "id": e.id,
            "clause_type": e.clause_type,
            "preferred_language": e.preferred_language,
            "fallback_language": e.fallback_language,
            "prohibited_language": e.prohibited_language,
            "risk_weight": e.risk_weight,
        }
        for e in entries
    ]


@router.post("/playbook")
async def create_playbook_entry(
    clause_type: str = Query(...),
    preferred_language: str = Query(None),
    fallback_language: str = Query(None),
    prohibited_language: str = Query(None),
    risk_weight: float = Query(1.0),
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(require_role("owner", "admin")),
):
    """Create or update a playbook entry."""
    # Check existing
    result = await db.execute(
        select(ClausePlaybook).where(
            ClausePlaybook.tenant_id == current_user.tenant_id,
            ClausePlaybook.clause_type == clause_type,
        )
    )
    existing = result.scalar_one_or_none()

    if existing:
        existing.preferred_language = preferred_language or existing.preferred_language
        existing.fallback_language = fallback_language or existing.fallback_language
        existing.prohibited_language = prohibited_language or existing.prohibited_language
        existing.risk_weight = risk_weight
    else:
        entry = ClausePlaybook(
            tenant_id=current_user.tenant_id,
            clause_type=clause_type,
            preferred_language=preferred_language,
            fallback_language=fallback_language,
            prohibited_language=prohibited_language,
            risk_weight=risk_weight,
        )
        db.add(entry)

    await log_audit_event(
        db, current_user.tenant_id, current_user.user_id,
        "playbook_updated", "clause_playbook", clause_type,
    )

    return {"status": "saved", "clause_type": clause_type}


@router.get("/contracts/{contract_id}/compliance")
async def check_compliance(
    contract_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Check contract clause compliance against playbook."""
    await assert_contract_access_or_404(db, current_user, contract_id)
    return await check_contract_compliance(db, current_user.tenant_id, contract_id)


# ─── Diff Engine ──────────────────────────────────────────────

@router.post("/contracts/{contract_id}/diff")
async def document_diff(
    contract_id: str,
    doc_id_a: str = Query(..., description="First document ID"),
    doc_id_b: str = Query(..., description="Second document ID"),
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Compare two document versions within a contract."""
    await assert_contract_access_or_404(db, current_user, contract_id)
    doc_a = await _get_document(db, current_user.tenant_id, doc_id_a)
    doc_b = await _get_document(db, current_user.tenant_id, doc_id_b)

    if not doc_a or not doc_b:
        raise HTTPException(404, "Document not found")
    if not doc_a.text_content or not doc_b.text_content:
        raise HTTPException(400, "Documents must be processed first")

    return generate_change_summary(doc_a.text_content, doc_b.text_content)


# ─── Obligation Calendar ─────────────────────────────────────

@router.get("/calendar")
async def obligation_calendar(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Get obligation calendar events."""
    sd = date.fromisoformat(start_date) if start_date else None
    ed = date.fromisoformat(end_date) if end_date else None
    visible_contract_ids = await get_visible_contract_ids_for_user(db, current_user)
    return await get_obligation_calendar(
        db,
        current_user.tenant_id,
        sd,
        ed,
        status,
        visible_contract_ids=visible_contract_ids,
    )


@router.patch("/calendar/obligations/{obligation_id}")
async def update_calendar_obligation(
    obligation_id: str,
    payload: CalendarObligationUpdateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Update editable obligation calendar fields (owner, dates, notes, status)."""
    from datetime import datetime, timezone
    from app.models.notification import ObligationTracker
    from app.models.obligation import Obligation
    from app.models.user import User

    await ensure_obligation_tracker_table_async(db)

    obligation_result = await db.execute(
        select(Obligation).where(
            Obligation.id == obligation_id,
            Obligation.tenant_id == current_user.tenant_id,
        )
    )
    obligation = obligation_result.scalar_one_or_none()
    if not obligation:
        raise HTTPException(status_code=404, detail="Obligation not found")

    await assert_contract_edit_access_or_403(db, current_user, obligation.contract_id)

    updates = payload.model_dump(exclude_unset=True)

    if "status" in updates:
        status_value = (updates.get("status") or "").strip().lower()
        if not status_value or status_value not in CALENDAR_STATUS_VALUES:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid status. Allowed: {', '.join(sorted(CALENDAR_STATUS_VALUES))}",
            )
        updates["status"] = status_value

    responsible_user_id: str | None = None
    if "responsible_user_id" in updates:
        requested_id = (updates.get("responsible_user_id") or "").strip()
        responsible_user_id = requested_id or None
        if responsible_user_id:
            user_result = await db.execute(
                select(User).where(
                    User.id == responsible_user_id,
                    User.tenant_id == current_user.tenant_id,
                    User.is_active == True,
                )
            )
            if not user_result.scalar_one_or_none():
                raise HTTPException(status_code=400, detail="Responsible user not found or inactive")

    if "title" in updates:
        title_value = (updates.get("title") or "").strip()
        if not title_value:
            raise HTTPException(status_code=400, detail="Title cannot be empty")
        obligation.title = title_value
    if "description" in updates:
        obligation.description = (updates.get("description") or "").strip() or None
    if "obligated_party" in updates:
        obligation.obligated_party = (updates.get("obligated_party") or "").strip() or None
    if "obligation_type" in updates:
        obligation.obligation_type = (updates.get("obligation_type") or "").strip() or None
    if "due_date" in updates:
        obligation.due_date = updates.get("due_date")
    if "recurring" in updates:
        obligation.recurring = bool(updates.get("recurring"))
    if "frequency" in updates:
        obligation.frequency = (updates.get("frequency") or "").strip() or None
    if "status" in updates:
        obligation.status = updates["status"]

    tracker_result = await db.execute(
        select(ObligationTracker).where(
            ObligationTracker.tenant_id == current_user.tenant_id,
            ObligationTracker.obligation_id == obligation.id,
        ).order_by(ObligationTracker.created_at.desc()).limit(1)
    )
    tracker = tracker_result.scalar_one_or_none()

    tracker_field_requested = any(
        key in updates for key in ("responsible_user_id", "due_date", "status", "reminder_date", "notes")
    )
    if tracker_field_requested and not tracker:
        import uuid

        tracker = ObligationTracker(
            id=str(uuid.uuid4()),
            tenant_id=current_user.tenant_id,
            contract_id=obligation.contract_id,
            obligation_id=obligation.id,
            status="pending",
            due_date=obligation.due_date,
        )
        db.add(tracker)

    if tracker:
        if "responsible_user_id" in updates:
            tracker.assigned_to = responsible_user_id
        if "due_date" in updates:
            tracker.due_date = updates.get("due_date")
        if "status" in updates:
            mapped_status = updates["status"]
            if mapped_status == "active":
                mapped_status = "pending"
            tracker.status = mapped_status
            if mapped_status == "completed":
                tracker.completed_at = datetime.now(timezone.utc)
            elif "status" in updates and tracker.completed_at is not None:
                tracker.completed_at = None
        if "reminder_date" in updates:
            tracker.reminder_date = updates.get("reminder_date")
        if "notes" in updates:
            tracker.notes = (updates.get("notes") or "").strip() or None

    await log_audit_event(
        db,
        current_user.tenant_id,
        current_user.user_id,
        "obligation_calendar_updated",
        "obligation",
        obligation.id,
        {
            "contract_id": obligation.contract_id,
            "fields": sorted(list(updates.keys())),
        },
    )

    refreshed = await get_obligation_calendar(
        db,
        current_user.tenant_id,
        visible_contract_ids=[obligation.contract_id],
    )
    for event in refreshed:
        if event.get("id") == obligation.id:
            return event

    raise HTTPException(status_code=500, detail="Obligation updated but refresh failed")


@router.post("/calendar/escalate")
async def escalate_obligations(
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(require_role("owner", "admin")),
):
    """Check and escalate overdue obligations."""
    return await check_and_escalate(db, current_user.tenant_id)


@router.get("/calendar/export")
async def export_obligations(
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Export obligations as CSV."""
    visible_contract_ids = await get_visible_contract_ids_for_user(db, current_user)
    csv_content = await export_obligations_csv(
        db,
        current_user.tenant_id,
        visible_contract_ids=visible_contract_ids,
    )
    return Response(
        content=csv_content,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=obligations.csv"},
    )


# ─── Dashboards ───────────────────────────────────────────────

@router.get("/dashboard/renewals")
async def renewals_dashboard(
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    visible_contract_ids = await get_visible_contract_ids_for_user(db, current_user)
    return await get_renewal_dashboard(
        db,
        current_user.tenant_id,
        visible_contract_ids=visible_contract_ids,
    )


@router.get("/dashboard/spend")
async def spend_dashboard(
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    visible_contract_ids = await get_visible_contract_ids_for_user(db, current_user)
    return await get_spend_dashboard(
        db,
        current_user.tenant_id,
        visible_contract_ids=visible_contract_ids,
    )


@router.get("/dashboard/revenue")
async def revenue_dashboard(
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    visible_contract_ids = await get_visible_contract_ids_for_user(db, current_user)
    return await get_revenue_dashboard(
        db,
        current_user.tenant_id,
        visible_contract_ids=visible_contract_ids,
    )


# ─── Anomaly Detection ───────────────────────────────────────

@router.get("/contracts/{contract_id}/anomalies")
async def contract_anomalies(
    contract_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    await assert_contract_access_or_404(db, current_user, contract_id)
    return await detect_anomalies(db, current_user.tenant_id, contract_id)


@router.get("/contracts/{contract_id}/integrity")
async def contract_integrity(
    contract_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    await assert_contract_access_or_404(db, current_user, contract_id)
    return await run_integrity_checks(db, current_user.tenant_id, contract_id)


# ─── Clause Library ──────────────────────────────────────────

@router.get("/clauses/search")
async def search_clauses(
    query: str = Query(..., min_length=1),
    clause_type: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Search clause library by type or text."""
    visible_contract_ids = await get_visible_contract_ids_for_user(db, current_user)
    q = select(ClauseLibrary).where(ClauseLibrary.tenant_id == current_user.tenant_id)
    if clause_type:
        q = q.where(ClauseLibrary.clause_type == clause_type)
    q = q.limit(50)

    result = await db.execute(q)
    clauses = result.scalars().all()

    # Filter by text similarity
    query_lower = query.lower()
    matches = []
    for c in clauses:
        if visible_contract_ids is not None and c.contract_id and c.contract_id not in visible_contract_ids:
            continue
        if query_lower in c.clause_text.lower() or query_lower in (c.summary or "").lower():
            matches.append({
                "id": c.id,
                "clause_type": c.clause_type,
                "summary": c.summary,
                "contract_id": c.contract_id,
                "risk_level": c.risk_level,
                "compliant": c.compliant,
                "deviation_score": c.playbook_deviation_score,
            })

    return {"results": matches, "total": len(matches)}


# ─── Legal Hold ───────────────────────────────────────────────

@router.post("/contracts/{contract_id}/legal-hold")
async def place_legal_hold(
    contract_id: str,
    reason: str = Query(...),
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(require_role("owner", "admin")),
):
    """Place a legal hold on a contract (prevents edits/deletion)."""
    await assert_contract_access_or_404(db, current_user, contract_id)
    hold = LegalHold(
        tenant_id=current_user.tenant_id,
        contract_id=contract_id,
        reason=reason,
        initiated_by=current_user.user_id,
    )
    db.add(hold)

    await log_audit_event(
        db, current_user.tenant_id, current_user.user_id,
        "legal_hold_placed", "contract", contract_id,
        {"reason": reason},
    )

    return {"status": "legal_hold_placed", "hold_id": hold.id}


@router.delete("/contracts/{contract_id}/legal-hold")
async def release_legal_hold(
    contract_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(require_role("owner")),
):
    """Release a legal hold (owner only)."""
    await assert_contract_access_or_404(db, current_user, contract_id)
    from datetime import datetime, timezone
    result = await db.execute(
        select(LegalHold).where(
            LegalHold.contract_id == contract_id,
            LegalHold.tenant_id == current_user.tenant_id,
            LegalHold.is_active == True,
        )
    )
    hold = result.scalar_one_or_none()
    if not hold:
        raise HTTPException(404, "No active legal hold found")

    hold.is_active = False
    hold.released_by = current_user.user_id
    hold.released_at = datetime.now(timezone.utc)

    await log_audit_event(
        db, current_user.tenant_id, current_user.user_id,
        "legal_hold_released", "contract", contract_id,
    )

    return {"status": "legal_hold_released"}


# ─── Export / eDiscovery ──────────────────────────────────────

@router.get("/contracts/{contract_id}/export")
async def export_contract_package(
    contract_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Export complete contract package (metadata + fields + audit)."""
    await assert_contract_access_or_404(db, current_user, contract_id)
    from app.models.extraction import ExtractedField
    from app.models.audit import AuditLog

    result = await db.execute(
        select(Contract).where(
            Contract.id == contract_id,
            Contract.tenant_id == current_user.tenant_id,
        )
    )
    contract = result.scalar_one_or_none()
    if not contract:
        raise HTTPException(404, "Contract not found")

    # Get all related data
    fields_result = await db.execute(
        select(ExtractedField).where(ExtractedField.contract_id == contract_id)
    )
    audit_result = await db.execute(
        select(AuditLog).where(
            AuditLog.resource_type == "contract",
            AuditLog.resource_id == contract_id,
            AuditLog.tenant_id == current_user.tenant_id,
        ).order_by(AuditLog.timestamp)
    )

    await log_audit_event(
        db, current_user.tenant_id, current_user.user_id,
        "contract_exported", "contract", contract_id,
    )

    contract_title = contract.title if not is_placeholder_contract_name(contract.title) else "Untitled Contract"
    party_b = pick_first_non_placeholder([contract.party_b, contract.party_a], is_placeholder_customer)
    party_a = pick_first_non_placeholder([contract.party_a, contract.party_b], is_placeholder_customer)
    total_value = (
        None
        if (is_placeholder_total_value(contract.total_value) and is_placeholder_payment_terms(contract.payment_terms))
        else contract.total_value
    )
    exported_fields = []
    for f in fields_result.scalars().all():
        field_value = (f.human_value or f.field_value or "").strip()
        if (
            f.field_name == "customer_name"
            and is_placeholder_customer(field_value)
            and not f.human_verified
        ):
            continue
        if (
            f.field_name == "contract_name"
            and is_placeholder_contract_name(field_value)
            and not f.human_verified
        ):
            continue
        exported_fields.append(
            {"name": f.field_name, "value": f.human_value or f.field_value, "confidence": f.confidence}
        )

    return {
        "contract": {
            "id": contract.id, "title": contract_title,
            "status": contract.status, "type": contract.contract_type,
            "party_a": party_a, "party_b": party_b,
            "effective_date": str(contract.effective_date) if contract.effective_date else None,
            "expiration_date": str(contract.expiration_date) if contract.expiration_date else None,
            "total_value": total_value,
        },
        "extracted_fields": exported_fields,
        "audit_trail": [
            {"action": a.action, "user_id": a.user_id, "timestamp": a.timestamp.isoformat(), "details": a.details}
            for a in audit_result.scalars().all()
        ],
        "exported_at": datetime.now(timezone.utc).isoformat() if True else "",
    }


# ─── Metrics ──────────────────────────────────────────────────

@router.get("/metrics/extraction")
async def extraction_metrics(
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Get extraction accuracy and review metrics."""
    from app.models.extraction import ExtractionRun
    from app.models.review import ReviewTask
    from sqlalchemy import func, or_

    visible_contract_ids = await get_visible_contract_ids_for_user(db, current_user)
    run_filters = [ExtractionRun.tenant_id == current_user.tenant_id]
    review_filters = [
        ReviewTask.tenant_id == current_user.tenant_id,
        ReviewTask.status == "pending",
    ]
    if visible_contract_ids is not None:
        if not visible_contract_ids:
            return {
                "total_extractions": 0,
                "avg_confidence": 0,
                "pending_reviews": 0,
            }
        allowed = list(visible_contract_ids)
        run_filters.append(ExtractionRun.contract_id.in_(allowed))
        review_filters.append(
            or_(
                ReviewTask.contract_id.is_(None),
                ReviewTask.contract_id.in_(allowed),
            )
        )

    runs = await db.execute(
        select(
            func.count(ExtractionRun.id),
            func.avg(ExtractionRun.confidence_score),
        ).where(*run_filters)
    )
    run_stats = runs.one()

    reviews = await db.execute(
        select(
            func.count(ReviewTask.id),
        ).where(*review_filters)
    )
    pending_reviews = reviews.scalar()

    return {
        "total_extractions": run_stats[0],
        "avg_confidence": float(run_stats[1]) if run_stats[1] else 0,
        "pending_reviews": pending_reviews,
    }


# ─── Security Endpoints ──────────────────────────────────────

@router.get("/security/audit-log")
async def export_audit_log(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    limit: int = Query(1000, le=10000),
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(require_role("owner", "admin")),
):
    """Export audit log entries."""
    from app.models.audit import AuditLog

    query = select(AuditLog).where(
        AuditLog.tenant_id == current_user.tenant_id,
    ).order_by(AuditLog.timestamp.desc()).limit(limit)

    result = await db.execute(query)
    logs = result.scalars().all()

    return [
        {
            "id": l.id,
            "action": l.action,
            "resource_type": l.resource_type,
            "resource_id": l.resource_id,
            "user_id": l.user_id,
            "ip_address": l.ip_address,
            "timestamp": l.timestamp.isoformat(),
            "details": l.details,
        }
        for l in logs
    ]


@router.get("/security/access-review")
async def access_review_report(
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(require_role("owner", "admin")),
):
    """Generate access review report."""
    from app.models.user import User

    result = await db.execute(
        select(User).where(User.tenant_id == current_user.tenant_id)
    )
    users = result.scalars().all()

    return {
        "report_date": date.today().isoformat(),
        "tenant_id": current_user.tenant_id,
        "users": [
            {
                "id": u.id,
                "email": u.email,
                "full_name": u.full_name,
                "role": u.role,
                "is_active": u.is_active,
                "last_login": u.last_login.isoformat() if u.last_login else None,
                "created_at": u.created_at.isoformat(),
            }
            for u in users
        ],
        "total_users": len(users),
        "active_users": sum(1 for u in users if u.is_active),
    }


async def _get_document(db: AsyncSession, tenant_id: str, doc_id: str):
    result = await db.execute(
        select(ContractDocument).where(
            ContractDocument.id == doc_id,
            ContractDocument.tenant_id == tenant_id,
        )
    )
    return result.scalar_one_or_none()


# ─── HITL Control Center ────────────────────────────────────

@router.post("/contracts/{contract_id}/re-extract")
async def rerun_extraction(
    contract_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(require_role("owner", "admin", "editor")),
):
    """Re-run AI extraction for a contract (clears previous results)."""
    await assert_contract_edit_access_or_403(db, current_user, contract_id)

    # Verify contract
    result = await db.execute(
        select(Contract).where(
            Contract.id == contract_id,
            Contract.tenant_id == current_user.tenant_id,
        )
    )
    contract = result.scalar_one_or_none()
    if not contract:
        raise HTTPException(404, "Contract not found")

    # Get documents for this contract
    doc_result = await db.execute(
        select(ContractDocument).where(
            ContractDocument.contract_id == contract_id,
            ContractDocument.tenant_id == current_user.tenant_id,
        )
    )
    documents = doc_result.scalars().all()
    if not documents:
        raise HTTPException(400, "No documents found for this contract")

    ingestion_mode = settings.INGESTION_MODE.strip().lower()
    if ingestion_mode not in {"queue", "inline"}:
        raise HTTPException(500, "Invalid INGESTION_MODE; expected 'queue' or 'inline'")

    # Queue re-extraction for documents that are not currently active.
    queue_errors: list[str] = []
    jobs = []
    jobs = []
    skipped_active = 0
    for doc in documents:
        status = (doc.processing_status or "").strip().lower()
        if status in ACTIVE_DOCUMENT_PROCESSING_STATUSES:
            skipped_active += 1
            continue
        doc.processing_status = "queued"
        doc.processing_error = None
        if ingestion_mode == "queue":
            from app.core.redis import ingestion_queue

            try:
                job = ingestion_queue.enqueue(
                    "app.workers.ingestion_worker.process_document",
                    doc.id, current_user.tenant_id,
                    job_timeout=600,
                )
                jobs.append({"document_id": doc.id, "job_id": job.id})
            except Exception as exc:
                queue_errors.append(f"{doc.id}: {exc}")
        else:
            jobs.append({"document_id": doc.id, "job_id": None})

    if queue_errors:
        raise HTTPException(503, f"Ingestion queue unavailable: {'; '.join(queue_errors[:3])}")

    if len(jobs) == 0:
        raise HTTPException(409, "All contract documents are currently processing. Try again shortly.")

    await log_audit_event(
        db, current_user.tenant_id, current_user.user_id,
        "extraction_rerun", "contract", contract_id,
        {
            "documents_total": len(documents),
            "documents_queued": len(jobs),
            "documents_skipped_active": skipped_active,
        },
    )

    return {
        "status": "queued",
        "mode": ingestion_mode,
        "contract_id": contract_id,
        "documents_queued": len(jobs),
        "documents_skipped_active": skipped_active,
        "jobs": jobs,
    }


@router.post("/contracts/re-extract-all")
async def rerun_extraction_all_contracts(
    include_pending_only: bool = Query(False),
    limit: int = Query(5000, ge=1, le=20000),
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(require_role("owner", "admin", "editor")),
):
    """Re-run AI extraction for all visible contracts in this tenant."""
    visible_contract_ids = await get_visible_contract_ids_for_user(db, current_user)
    if visible_contract_ids is not None and not visible_contract_ids:
        return {
            "status": "noop",
            "mode": settings.INGESTION_MODE.strip().lower(),
            "contracts_total": 0,
            "contracts_queued": 0,
            "contracts_without_documents": 0,
            "contracts_all_active": 0,
            "documents_total": 0,
            "documents_queued": 0,
            "documents_skipped_active": 0,
            "jobs": [],
        }

    contract_query = select(Contract.id).where(Contract.tenant_id == current_user.tenant_id)
    if include_pending_only:
        contract_query = contract_query.where(
            func.lower(Contract.status).like("%pending%")
        )
    if visible_contract_ids is not None:
        contract_query = contract_query.where(Contract.id.in_(list(visible_contract_ids)))
    contract_query = contract_query.order_by(Contract.created_at.desc()).limit(limit)

    contract_result = await db.execute(contract_query)
    contract_ids = [row[0] for row in contract_result.all()]

    if not contract_ids:
        return {
            "status": "noop",
            "mode": settings.INGESTION_MODE.strip().lower(),
            "contracts_total": 0,
            "contracts_queued": 0,
            "contracts_without_documents": 0,
            "contracts_all_active": 0,
            "documents_total": 0,
            "documents_queued": 0,
            "documents_skipped_active": 0,
            "jobs": [],
        }

    doc_result = await db.execute(
        select(ContractDocument).where(
            ContractDocument.tenant_id == current_user.tenant_id,
            ContractDocument.contract_id.in_(contract_ids),
        )
    )
    docs = doc_result.scalars().all()
    docs_by_contract: dict[str, list[ContractDocument]] = defaultdict(list)
    for doc in docs:
        if doc.contract_id:
            docs_by_contract[doc.contract_id].append(doc)

    ingestion_mode = settings.INGESTION_MODE.strip().lower()
    if ingestion_mode not in {"queue", "inline"}:
        raise HTTPException(500, "Invalid INGESTION_MODE; expected 'queue' or 'inline'")

    jobs: list[dict] = []
    queue_errors: list[str] = []
    contracts_queued = 0
    contracts_without_documents = 0
    contracts_all_active = 0
    documents_total = 0
    documents_queued = 0
    documents_skipped_active = 0

    for contract_id in contract_ids:
        contract_docs = docs_by_contract.get(contract_id, [])
        if not contract_docs:
            contracts_without_documents += 1
            continue

        documents_total += len(contract_docs)
        queued_for_contract = 0
        for doc in contract_docs:
            status = (doc.processing_status or "").strip().lower()
            if status in ACTIVE_DOCUMENT_PROCESSING_STATUSES:
                documents_skipped_active += 1
                continue

            doc.processing_status = "queued"
            doc.processing_error = None
            queued_for_contract += 1
            documents_queued += 1

            if ingestion_mode == "queue":
                from app.core.redis import ingestion_queue

                try:
                    job = ingestion_queue.enqueue(
                        "app.workers.ingestion_worker.process_document",
                        doc.id, current_user.tenant_id,
                        job_timeout=600,
                    )
                    jobs.append({"contract_id": contract_id, "document_id": doc.id, "job_id": job.id})
                except Exception as exc:
                    queue_errors.append(f"{doc.id}: {exc}")
            else:
                jobs.append({"contract_id": contract_id, "document_id": doc.id, "job_id": None})

        if queued_for_contract > 0:
            contracts_queued += 1
        else:
            contracts_all_active += 1

    if queue_errors:
        raise HTTPException(503, f"Ingestion queue unavailable: {'; '.join(queue_errors[:3])}")

    await log_audit_event(
        db,
        current_user.tenant_id,
        current_user.user_id,
        "extraction_rerun_all",
        "contract",
        "all",
        {
            "include_pending_only": include_pending_only,
            "contracts_total": len(contract_ids),
            "contracts_queued": contracts_queued,
            "contracts_without_documents": contracts_without_documents,
            "contracts_all_active": contracts_all_active,
            "documents_total": documents_total,
            "documents_queued": documents_queued,
            "documents_skipped_active": documents_skipped_active,
            "mode": ingestion_mode,
        },
    )

    return {
        "status": "queued" if documents_queued > 0 else "noop",
        "mode": ingestion_mode,
        "contracts_total": len(contract_ids),
        "contracts_queued": contracts_queued,
        "contracts_without_documents": contracts_without_documents,
        "contracts_all_active": contracts_all_active,
        "documents_total": documents_total,
        "documents_queued": documents_queued,
        "documents_skipped_active": documents_skipped_active,
        "jobs": jobs,
    }


@router.post("/fields/bulk-approve")
async def bulk_approve_fields(
    field_ids: list[str] = Query(..., description="List of field IDs to approve"),
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(require_role("owner", "admin")),
):
    """Bulk approve extracted fields (mark as human-verified)."""
    from app.models.extraction import ExtractedField

    result = await db.execute(
        select(ExtractedField).where(
            ExtractedField.id.in_(field_ids),
            ExtractedField.tenant_id == current_user.tenant_id,
        )
    )
    fields = result.scalars().all()

    approved = 0
    for field in fields:
        if not field.human_verified:
            field.human_verified = True
            field.needs_review = False
            approved += 1

    await log_audit_event(
        db, current_user.tenant_id, current_user.user_id,
        "fields_bulk_approved", "extracted_field", ",".join(field_ids[:10]),
        {"approved_count": approved},
    )

    return {"approved": approved, "total_requested": len(field_ids)}


@router.get("/hitl/queue")
async def hitl_review_queue(
    priority: Optional[str] = Query(None),
    limit: int = Query(50, le=200),
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Get HITL review queue with pending items."""
    from app.models.extraction import ExtractedField, ExtractionRun
    visible_contract_ids = await get_visible_contract_ids_for_user(db, current_user)
    if visible_contract_ids is not None and not visible_contract_ids:
        return {
            "pending_fields": [],
            "failed_extractions": [],
            "total_pending_fields": 0,
            "total_failed_runs": 0,
        }

    # Fields needing review
    field_q = select(ExtractedField).where(
        ExtractedField.tenant_id == current_user.tenant_id,
        ExtractedField.needs_review == True,
        ExtractedField.human_verified == False,
    ).limit(limit)
    if visible_contract_ids is not None:
        field_q = field_q.where(ExtractedField.contract_id.in_(list(visible_contract_ids)))

    result = await db.execute(field_q)
    fields = result.scalars().all()

    # Low confidence runs
    run_q = select(ExtractionRun).where(
        ExtractionRun.tenant_id == current_user.tenant_id,
        ExtractionRun.status.in_(["partial", "failed"]),
    ).limit(20)
    if visible_contract_ids is not None:
        run_q = run_q.where(ExtractionRun.contract_id.in_(list(visible_contract_ids)))

    run_result = await db.execute(run_q)
    runs = run_result.scalars().all()

    filtered_fields = []
    for f in fields:
        field_value = (f.human_value or f.field_value or "").strip()
        if (
            f.field_name == "customer_name"
            and is_placeholder_customer(field_value)
            and not f.human_verified
        ):
            continue
        if (
            f.field_name == "contract_name"
            and is_placeholder_contract_name(field_value)
            and not f.human_verified
        ):
            continue
        filtered_fields.append(f)

    return {
        "pending_fields": [
            {
                "id": f.id,
                "contract_id": f.contract_id,
                "field_name": f.field_name,
                "field_value": f.field_value,
                "confidence": f.confidence,
                "source_snippet": f.source_snippet,
                "page_number": f.page_number,
            }
            for f in filtered_fields
        ],
        "failed_extractions": [
            {
                "id": r.id,
                "contract_id": r.contract_id,
                "status": r.status,
                "confidence_score": r.confidence_score,
                "error_message": r.error_message,
                "completed_at": r.completed_at.isoformat() if r.completed_at else None,
            }
            for r in runs
        ],
        "total_pending_fields": len(filtered_fields),
        "total_failed_runs": len(runs),
    }


# ─── Revenue Recognition ────────────────────────────────────

@router.get("/revenue-recognition")
async def revenue_recognition(
    contract_id: Optional[str] = Query(None),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Get ASC 606 revenue recognition schedule."""
    from app.services.revenue import get_revenue_recognition
    sd = date.fromisoformat(start_date) if start_date else None
    ed = date.fromisoformat(end_date) if end_date else None
    if contract_id:
        await assert_contract_access_or_404(db, current_user, contract_id)
    visible_contract_ids = await get_visible_contract_ids_for_user(db, current_user)
    return await get_revenue_recognition(
        db,
        current_user.tenant_id,
        contract_id,
        sd,
        ed,
        visible_contract_ids=visible_contract_ids,
    )


@router.get("/billing-schedule")
async def billing_schedule(
    contract_id: Optional[str] = Query(None),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Get contract billing schedule rows."""
    from app.services.revenue import get_billing_schedule

    sd = date.fromisoformat(start_date) if start_date else None
    ed = date.fromisoformat(end_date) if end_date else None
    if contract_id:
        await assert_contract_access_or_404(db, current_user, contract_id)
    visible_contract_ids = await get_visible_contract_ids_for_user(db, current_user)
    return await get_billing_schedule(
        db,
        current_user.tenant_id,
        contract_id=contract_id,
        start_date=sd,
        end_date=ed,
        status=status,
        visible_contract_ids=visible_contract_ids,
    )


@router.get("/revenue-recognition/export")
async def export_revenue_csv(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Export revenue recognition schedule as CSV."""
    from app.services.revenue import export_revenue_csv as _export
    sd = date.fromisoformat(start_date) if start_date else None
    ed = date.fromisoformat(end_date) if end_date else None
    visible_contract_ids = await get_visible_contract_ids_for_user(db, current_user)
    csv_content = await _export(
        db,
        current_user.tenant_id,
        sd,
        ed,
        visible_contract_ids=visible_contract_ids,
    )
    return Response(
        content=csv_content,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=revenue-recognition.csv"},
    )


@router.get("/billing-schedule/export")
async def export_billing_schedule_csv(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Export billing schedule rows as CSV."""
    from app.services.revenue import export_billing_csv as _export_billing

    sd = date.fromisoformat(start_date) if start_date else None
    ed = date.fromisoformat(end_date) if end_date else None
    visible_contract_ids = await get_visible_contract_ids_for_user(db, current_user)
    csv_content = await _export_billing(
        db,
        current_user.tenant_id,
        sd,
        ed,
        visible_contract_ids=visible_contract_ids,
    )
    return Response(
        content=csv_content,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=billing-schedule.csv"},
    )


# ─── Notice Generator ────────────────────────────────────────

@router.post("/contracts/{contract_id}/notices")
async def generate_notice(
    contract_id: str,
    notice_type: str = Query(..., description="termination, renewal_optout, obligation_reminder"),
    sender_name: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Generate a contractual notice (termination, renewal opt-out, etc.)."""
    await assert_contract_access_or_404(db, current_user, contract_id)
    from app.services.notice_generator import generate_notice as _generate

    try:
        result = await _generate(db, current_user.tenant_id, contract_id, notice_type, sender_name)
    except ValueError as e:
        raise HTTPException(400, str(e))

    await log_audit_event(
        db, current_user.tenant_id, current_user.user_id,
        "notice_generated", "contract", contract_id,
        {"notice_type": notice_type},
    )

    return result


@router.get("/notices/pending")
async def pending_notices(
    days_ahead: int = Query(60, le=365),
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Get contracts that need notices generated soon."""
    from app.services.notice_generator import get_pending_notices
    visible_contract_ids = await get_visible_contract_ids_for_user(db, current_user)
    return await get_pending_notices(
        db,
        current_user.tenant_id,
        days_ahead,
        visible_contract_ids=visible_contract_ids,
    )


# Import datetime at module level for export endpoint
from datetime import datetime, timezone
