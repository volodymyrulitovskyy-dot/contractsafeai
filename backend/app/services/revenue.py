"""Revenue recognition service - ASC 606 compliant rev-rec schedules."""

import csv
import io
from datetime import date, timedelta
from typing import Optional
from dateutil.relativedelta import relativedelta
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.contract import Contract
from app.models.milestone import Milestone


async def get_revenue_recognition(
    db: AsyncSession,
    tenant_id: str,
    contract_id: Optional[str] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> dict:
    """Generate revenue recognition schedule.

    For each contract, allocates total_value across the contract period
    proportionally by month. If milestones exist with amounts, uses
    milestone-based recognition instead.
    """
    # Query contracts
    q = select(Contract).where(
        Contract.tenant_id == tenant_id,
        Contract.status.in_(["active", "expired"]),
    )
    if contract_id:
        q = q.where(Contract.id == contract_id)

    result = await db.execute(q)
    contracts = result.scalars().all()

    schedules = []
    total_recognized = 0.0
    total_deferred = 0.0

    for contract in contracts:
        if not contract.total_value or not contract.effective_date:
            continue

        # Get milestones for this contract
        m_result = await db.execute(
            select(Milestone).where(
                Milestone.contract_id == contract.id,
                Milestone.tenant_id == tenant_id,
            )
        )
        milestones = m_result.scalars().all()

        revenue_milestones = [m for m in milestones if m.milestone_type == "revenue" and m.amount]

        if revenue_milestones:
            # Milestone-based recognition
            schedule = _milestone_based_schedule(contract, revenue_milestones)
        else:
            # Straight-line recognition over contract period
            schedule = _straight_line_schedule(contract, start_date, end_date)

        recognized = sum(entry["amount"] for entry in schedule if entry["recognized"])
        deferred = contract.total_value - recognized

        schedules.append({
            "contract_id": contract.id,
            "contract_title": contract.title,
            "party_b": contract.party_b,
            "total_value": contract.total_value,
            "currency": contract.currency or "USD",
            "recognized": round(recognized, 2),
            "deferred": round(max(deferred, 0), 2),
            "method": "milestone" if revenue_milestones else "straight_line",
            "entries": schedule,
        })

        total_recognized += recognized
        total_deferred += max(deferred, 0)

    return {
        "schedules": schedules,
        "summary": {
            "total_contracts": len(schedules),
            "total_recognized": round(total_recognized, 2),
            "total_deferred": round(total_deferred, 2),
        },
    }


def _milestone_based_schedule(contract, milestones) -> list[dict]:
    """Revenue recognized at milestone completion."""
    today = date.today()
    entries = []

    for m in sorted(milestones, key=lambda x: x.due_date or date.max):
        recognized = m.status == "completed" or (m.due_date and m.due_date <= today)
        entries.append({
            "month": m.due_date.strftime("%Y-%m") if m.due_date else "unscheduled",
            "description": m.title,
            "amount": round(m.amount, 2),
            "recognized": recognized,
            "milestone_id": m.id,
        })

    return entries


def _straight_line_schedule(
    contract,
    filter_start: Optional[date] = None,
    filter_end: Optional[date] = None,
) -> list[dict]:
    """Straight-line revenue recognition over contract period."""
    today = date.today()
    start = contract.effective_date
    end = contract.expiration_date or (start + relativedelta(months=12))

    # Calculate months
    months = []
    current = date(start.year, start.month, 1)
    end_month = date(end.year, end.month, 1)

    while current <= end_month:
        months.append(current)
        current += relativedelta(months=1)

    if not months:
        return []

    monthly_amount = round(contract.total_value / len(months), 2)

    # Adjust last month for rounding
    entries = []
    for i, month in enumerate(months):
        if filter_start and month < date(filter_start.year, filter_start.month, 1):
            continue
        if filter_end and month > date(filter_end.year, filter_end.month, 1):
            continue

        amount = monthly_amount
        if i == len(months) - 1:
            # Last month gets remainder
            amount = round(contract.total_value - monthly_amount * (len(months) - 1), 2)

        entries.append({
            "month": month.strftime("%Y-%m"),
            "description": f"Straight-line allocation",
            "amount": amount,
            "recognized": month <= date(today.year, today.month, 1),
        })

    return entries


async def export_revenue_csv(
    db: AsyncSession,
    tenant_id: str,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> str:
    """Export revenue recognition schedule as CSV."""
    data = await get_revenue_recognition(db, tenant_id, start_date=start_date, end_date=end_date)

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Contract ID", "Contract Title", "Counterparty", "Total Value",
        "Currency", "Month", "Amount", "Description", "Recognized", "Method"
    ])

    for schedule in data["schedules"]:
        for entry in schedule["entries"]:
            writer.writerow([
                schedule["contract_id"],
                schedule["contract_title"],
                schedule["party_b"] or "",
                schedule["total_value"],
                schedule["currency"],
                entry["month"],
                entry["amount"],
                entry["description"],
                "Yes" if entry["recognized"] else "No",
                schedule["method"],
            ])

    return output.getvalue()
