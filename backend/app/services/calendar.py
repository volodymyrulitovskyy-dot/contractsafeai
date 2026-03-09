"""Obligation Calendar & Notification Engine."""

import csv
import io
from datetime import date, timedelta, datetime, timezone
from typing import Optional
from sqlalchemy import select, and_, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import SQLAlchemyError

from app.core.placeholder_data import (
    is_placeholder_contract_name,
    is_placeholder_customer,
    pick_first_non_placeholder,
)
from app.models.obligation import Obligation
from app.models.contract import Contract
from app.models.notification import ObligationTracker, NotificationLog
from app.models.user import User


async def ensure_obligation_tracker_table_async(db: AsyncSession) -> None:
    """Create obligation tracker table/indexes in environments without migrations."""
    await db.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS obligation_trackers (
                id VARCHAR(36) PRIMARY KEY,
                tenant_id VARCHAR(36) NOT NULL REFERENCES tenants(id),
                contract_id VARCHAR(36) NOT NULL REFERENCES contracts(id),
                obligation_id VARCHAR(36) NOT NULL REFERENCES obligations(id),
                status VARCHAR(20) NOT NULL DEFAULT 'pending',
                due_date DATE NULL,
                reminder_sent BOOLEAN NOT NULL DEFAULT FALSE,
                reminder_date DATE NULL,
                escalated BOOLEAN NOT NULL DEFAULT FALSE,
                escalation_date DATE NULL,
                assigned_to VARCHAR(36) NULL,
                completed_at TIMESTAMPTZ NULL,
                notes TEXT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """
        )
    )
    await db.execute(
        text(
            """
            CREATE INDEX IF NOT EXISTS ix_obligation_tracker_tenant_status
            ON obligation_trackers (tenant_id, status)
            """
        )
    )
    await db.execute(
        text(
            """
            CREATE INDEX IF NOT EXISTS ix_obligation_tracker_due
            ON obligation_trackers (tenant_id, due_date)
            """
        )
    )
    # Backward-compatible column additions for older environments.
    for ddl in [
        "ALTER TABLE obligation_trackers ADD COLUMN IF NOT EXISTS assigned_to VARCHAR(36) NULL",
        "ALTER TABLE obligation_trackers ADD COLUMN IF NOT EXISTS reminder_date DATE NULL",
        "ALTER TABLE obligation_trackers ADD COLUMN IF NOT EXISTS notes TEXT NULL",
        "ALTER TABLE obligation_trackers ADD COLUMN IF NOT EXISTS completed_at TIMESTAMPTZ NULL",
    ]:
        try:
            await db.execute(text(ddl))
        except SQLAlchemyError:
            # Ignore dialects that do not support IF NOT EXISTS on ADD COLUMN.
            pass


async def get_obligation_calendar(
    db: AsyncSession,
    tenant_id: str,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    status: Optional[str] = None,
    visible_contract_ids: Optional[set[str] | list[str]] = None,
) -> list[dict]:
    """Get all obligations as calendar events."""
    await ensure_obligation_tracker_table_async(db)

    if not start_date:
        start_date = date.today() - timedelta(days=30)
    if not end_date:
        end_date = date.today() + timedelta(days=365)

    query = select(Obligation, Contract).join(
        Contract, Contract.id == Obligation.contract_id
    ).where(
        Obligation.tenant_id == tenant_id,
    )
    if visible_contract_ids is not None:
        visible_ids = [cid for cid in visible_contract_ids if cid]
        if not visible_ids:
            return []
        query = query.where(Obligation.contract_id.in_(visible_ids))

    if status:
        query = query.where(Obligation.status == status)

    result = await db.execute(query)
    rows = result.all()
    obligation_ids = [obligation.id for obligation, _ in rows]

    tracker_by_obligation: dict[str, ObligationTracker] = {}
    if obligation_ids:
        tracker_result = await db.execute(
            select(ObligationTracker).where(
                ObligationTracker.tenant_id == tenant_id,
                ObligationTracker.obligation_id.in_(obligation_ids),
            ).order_by(ObligationTracker.created_at.desc())
        )
        for tracker in tracker_result.scalars().all():
            if tracker.obligation_id not in tracker_by_obligation:
                tracker_by_obligation[tracker.obligation_id] = tracker

    assignee_ids = {
        tracker.assigned_to
        for tracker in tracker_by_obligation.values()
        if tracker.assigned_to
    }
    assignee_by_id: dict[str, User] = {}
    if assignee_ids:
        user_result = await db.execute(
            select(User).where(
                User.tenant_id == tenant_id,
                User.id.in_(list(assignee_ids)),
            )
        )
        assignee_by_id = {user.id: user for user in user_result.scalars().all()}

    events = []
    for obligation, contract in rows:
        tracker = tracker_by_obligation.get(obligation.id)
        assignee = assignee_by_id.get(tracker.assigned_to) if tracker and tracker.assigned_to else None
        effective_due_date = tracker.due_date if tracker and tracker.due_date else obligation.due_date
        effective_status = tracker.status if tracker and tracker.status else obligation.status
        contract_title = contract.title if not is_placeholder_contract_name(contract.title) else "Untitled Contract"
        obligated_party = pick_first_non_placeholder(
            [obligation.obligated_party, contract.party_b, contract.party_a],
            is_placeholder_customer,
        )
        event = {
            "id": obligation.id,
            "title": obligation.title,
            "description": obligation.description,
            "contract_id": contract.id,
            "contract_title": contract_title,
            "obligated_party": obligated_party,
            "obligation_type": obligation.obligation_type,
            "due_date": str(effective_due_date) if effective_due_date else None,
            "recurring": obligation.recurring,
            "frequency": obligation.frequency,
            "status": effective_status,
            "responsible_user_id": tracker.assigned_to if tracker else None,
            "responsible_name": assignee.full_name if assignee else None,
            "responsible_email": assignee.email if assignee else None,
            "reminder_date": str(tracker.reminder_date) if tracker and tracker.reminder_date else None,
            "notes": tracker.notes if tracker else None,
            "completed_at": tracker.completed_at.isoformat() if tracker and tracker.completed_at else None,
        }

        # Determine urgency
        if effective_due_date:
            days_until = (effective_due_date - date.today()).days
            if days_until < 0:
                event["urgency"] = "overdue"
            elif days_until <= 7:
                event["urgency"] = "critical"
            elif days_until <= 30:
                event["urgency"] = "upcoming"
            else:
                event["urgency"] = "future"
        else:
            event["urgency"] = "no_date"

        events.append(event)

    events.sort(key=lambda e: e.get("due_date") or "9999-12-31")
    return events


async def check_and_escalate(db: AsyncSession, tenant_id: str) -> dict:
    """Check for overdue obligations and escalate."""
    await ensure_obligation_tracker_table_async(db)

    result = await db.execute(
        select(ObligationTracker).where(
            ObligationTracker.tenant_id == tenant_id,
            ObligationTracker.status == "pending",
            ObligationTracker.due_date < date.today(),
        )
    )
    overdue = result.scalars().all()

    escalated = 0
    notified = 0

    for tracker in overdue:
        days_overdue = (date.today() - tracker.due_date).days

        if days_overdue >= 7 and not tracker.escalated:
            tracker.status = "escalated"
            tracker.escalated = True
            tracker.escalation_date = date.today()
            escalated += 1

            # Create notification log
            db.add(NotificationLog(
                tenant_id=tenant_id,
                notification_type="obligation_escalation",
                recipient="admin",
                subject=f"Obligation escalated: overdue {days_overdue} days",
                body=f"Obligation tracker {tracker.id} is {days_overdue} days overdue.",
                related_id=tracker.obligation_id,
            ))
        elif not tracker.reminder_sent:
            tracker.reminder_sent = True
            tracker.reminder_date = date.today()
            notified += 1

            db.add(NotificationLog(
                tenant_id=tenant_id,
                notification_type="obligation_reminder",
                recipient="assigned_user",
                subject=f"Obligation overdue reminder",
                body=f"Obligation tracker {tracker.id} is overdue.",
                related_id=tracker.obligation_id,
            ))

    return {"escalated": escalated, "notified": notified, "total_overdue": len(overdue)}


async def export_obligations_csv(
    db: AsyncSession,
    tenant_id: str,
    visible_contract_ids: Optional[set[str] | list[str]] = None,
) -> str:
    """Export all obligations to CSV format."""
    events = await get_obligation_calendar(
        db,
        tenant_id,
        visible_contract_ids=visible_contract_ids,
    )

    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=[
        "id", "title", "contract_title", "obligated_party",
        "obligation_type", "due_date", "recurring", "frequency",
        "status", "urgency", "responsible_name", "responsible_email",
        "reminder_date", "notes",
    ])
    writer.writeheader()
    for e in events:
        writer.writerow({
            "id": e["id"],
            "title": e["title"],
            "contract_title": e.get("contract_title", ""),
            "obligated_party": e.get("obligated_party", ""),
            "obligation_type": e.get("obligation_type", ""),
            "due_date": e.get("due_date", ""),
            "recurring": e.get("recurring", False),
            "frequency": e.get("frequency", ""),
            "status": e.get("status", ""),
            "urgency": e.get("urgency", ""),
            "responsible_name": e.get("responsible_name", ""),
            "responsible_email": e.get("responsible_email", ""),
            "reminder_date": e.get("reminder_date", ""),
            "notes": e.get("notes", ""),
        })

    return output.getvalue()
