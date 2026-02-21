"""Obligation Calendar & Notification Engine."""

import csv
import io
from datetime import date, timedelta, datetime, timezone
from typing import Optional
from sqlalchemy import select, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.obligation import Obligation
from app.models.contract import Contract
from app.models.notification import ObligationTracker, NotificationLog


async def get_obligation_calendar(
    db: AsyncSession,
    tenant_id: str,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    status: Optional[str] = None,
) -> list[dict]:
    """Get all obligations as calendar events."""
    if not start_date:
        start_date = date.today() - timedelta(days=30)
    if not end_date:
        end_date = date.today() + timedelta(days=365)

    query = select(Obligation, Contract).join(
        Contract, Contract.id == Obligation.contract_id
    ).where(
        Obligation.tenant_id == tenant_id,
    )

    if status:
        query = query.where(Obligation.status == status)

    result = await db.execute(query)
    rows = result.all()

    events = []
    for obligation, contract in rows:
        event = {
            "id": obligation.id,
            "title": obligation.title,
            "description": obligation.description,
            "contract_id": contract.id,
            "contract_title": contract.title,
            "obligated_party": obligation.obligated_party,
            "obligation_type": obligation.obligation_type,
            "due_date": str(obligation.due_date) if obligation.due_date else None,
            "recurring": obligation.recurring,
            "frequency": obligation.frequency,
            "status": obligation.status,
        }

        # Determine urgency
        if obligation.due_date:
            days_until = (obligation.due_date - date.today()).days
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


async def export_obligations_csv(db: AsyncSession, tenant_id: str) -> str:
    """Export all obligations to CSV format."""
    events = await get_obligation_calendar(db, tenant_id)

    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=[
        "id", "title", "contract_title", "obligated_party",
        "obligation_type", "due_date", "recurring", "frequency",
        "status", "urgency",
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
        })

    return output.getvalue()
