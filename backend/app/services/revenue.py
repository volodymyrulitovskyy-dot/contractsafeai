"""Revenue and billing schedule services."""

import csv
import io
from collections import defaultdict
from datetime import date
from typing import Optional

from dateutil.relativedelta import relativedelta
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.placeholder_data import (
    is_placeholder_contract_name,
    is_placeholder_customer,
    is_placeholder_payment_terms,
    is_placeholder_total_value,
    pick_first_non_placeholder,
    scrub_text_if_placeholder,
)
from app.models.contract import Contract
from app.models.extraction import ExtractedField
from app.models.milestone import Milestone


def _clean_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned or None


async def _resolve_contract_labels(
    db: AsyncSession,
    tenant_id: str,
    contracts: list[Contract],
) -> dict[str, dict[str, str | None]]:
    """Resolve customer/contract labels from extracted fields with contract fallbacks."""
    labels: dict[str, dict[str, str | None]] = {
        c.id: {
            "customer_name": pick_first_non_placeholder(
                [_clean_text(c.party_b), _clean_text(c.party_a)],
                is_placeholder_customer,
            ),
            "contract_name": scrub_text_if_placeholder(_clean_text(c.title), is_placeholder_contract_name),
        }
        for c in contracts
    }
    contract_ids = [c.id for c in contracts]
    if not contract_ids:
        return labels

    result = await db.execute(
        select(ExtractedField).where(
            ExtractedField.tenant_id == tenant_id,
            ExtractedField.contract_id.in_(contract_ids),
            ExtractedField.field_name.in_(["customer_name", "contract_name"]),
        ).order_by(ExtractedField.created_at.desc())
    )
    for field in result.scalars().all():
        value = _clean_text(field.human_value or field.field_value)
        if not value:
            continue
        if field.field_name == "customer_name" and is_placeholder_customer(value) and not field.human_verified:
            continue
        if field.field_name == "contract_name" and is_placeholder_contract_name(value) and not field.human_verified:
            continue
        entry = labels.setdefault(field.contract_id, {"customer_name": None, "contract_name": None})
        if field.field_name == "customer_name" and not entry.get("customer_name"):
            entry["customer_name"] = value
        if field.field_name == "contract_name" and not entry.get("contract_name"):
            entry["contract_name"] = value
    return labels


def _month_start(day: date) -> date:
    return date(day.year, day.month, 1)


def _milestone_based_schedule(milestones: list[Milestone]) -> list[dict]:
    """Recognition based directly on milestone schedule rows."""
    today = date.today()
    entries: list[dict] = []
    for milestone in sorted(milestones, key=lambda x: x.due_date or date.max):
        if milestone.amount is None:
            continue
        is_recognized = milestone.status == "completed" or (
            milestone.due_date is not None and milestone.due_date <= today
        )
        period = milestone.due_date.strftime("%Y-%m") if milestone.due_date else "unscheduled"
        entries.append(
            {
                "month": period,  # backward compatible key
                "period": period,
                "description": milestone.title or "Milestone",
                "amount": round(float(milestone.amount), 2),
                "recognized": is_recognized,
                "milestone_id": milestone.id,
                "milestone_type": milestone.milestone_type,
                "due_date": milestone.due_date.isoformat() if milestone.due_date else None,
                "status": milestone.status,
            }
        )
    return entries


def _straight_line_schedule(
    contract: Contract,
    filter_start: Optional[date] = None,
    filter_end: Optional[date] = None,
) -> list[dict]:
    """Straight-line revenue recognition over contract period."""
    if contract.total_value is None or contract.total_value <= 0:
        return []
    if not contract.effective_date:
        return []

    today = date.today()
    start = contract.effective_date
    end = contract.expiration_date or (start + relativedelta(months=12))

    months: list[date] = []
    current = _month_start(start)
    end_month = _month_start(end)
    while current <= end_month:
        months.append(current)
        current += relativedelta(months=1)

    if not months:
        return []

    monthly_amount = round(float(contract.total_value) / len(months), 2)
    entries: list[dict] = []
    for idx, month in enumerate(months):
        if filter_start and month < _month_start(filter_start):
            continue
        if filter_end and month > _month_start(filter_end):
            continue
        amount = monthly_amount
        if idx == len(months) - 1:
            amount = round(float(contract.total_value) - monthly_amount * (len(months) - 1), 2)

        entries.append(
            {
                "month": month.strftime("%Y-%m"),  # backward compatible key
                "period": month.strftime("%Y-%m"),
                "description": "Straight-line allocation",
                "amount": amount,
                "recognized": month <= _month_start(today),
                "milestone_id": None,
                "milestone_type": "straight_line",
                "due_date": month.isoformat(),
                "status": "recognized" if month <= _month_start(today) else "deferred",
            }
        )

    return entries


async def get_revenue_recognition(
    db: AsyncSession,
    tenant_id: str,
    contract_id: Optional[str] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    visible_contract_ids: Optional[set[str] | list[str]] = None,
) -> dict:
    """Generate contract revenue recognition schedules for all visible contracts."""
    q = select(Contract).where(Contract.tenant_id == tenant_id)
    if visible_contract_ids is not None:
        visible_ids = [cid for cid in visible_contract_ids if cid]
        if not visible_ids:
            return {
                "schedules": [],
                "summary": {
                    "total_contracts": 0,
                    "total_recognized": 0.0,
                    "total_deferred": 0.0,
                },
            }
        q = q.where(Contract.id.in_(visible_ids))
    if contract_id:
        q = q.where(Contract.id == contract_id)

    contract_result = await db.execute(q.order_by(Contract.created_at.desc()))
    contracts = contract_result.scalars().all()
    if not contracts:
        return {
            "schedules": [],
            "summary": {
                "total_contracts": 0,
                "total_recognized": 0.0,
                "total_deferred": 0.0,
            },
        }

    contract_ids = [c.id for c in contracts]
    milestone_result = await db.execute(
        select(Milestone).where(
            Milestone.tenant_id == tenant_id,
            Milestone.contract_id.in_(contract_ids),
            Milestone.milestone_type.in_(["revenue", "billing"]),
        )
    )
    milestones_by_contract: dict[str, list[Milestone]] = defaultdict(list)
    for milestone in milestone_result.scalars().all():
        milestones_by_contract[milestone.contract_id].append(milestone)

    labels = await _resolve_contract_labels(db, tenant_id, contracts)

    schedules: list[dict] = []
    total_recognized = 0.0
    total_deferred = 0.0

    for contract in contracts:
        contract_milestones = milestones_by_contract.get(contract.id, [])
        revenue_milestones = [
            m for m in contract_milestones if m.milestone_type == "revenue" and m.amount is not None
        ]
        billing_milestones = [
            m for m in contract_milestones if m.milestone_type == "billing" and m.amount is not None
        ]

        if revenue_milestones:
            schedule_entries = _milestone_based_schedule(revenue_milestones)
            method = "revenue_milestones"
        elif billing_milestones:
            schedule_entries = _milestone_based_schedule(billing_milestones)
            method = "billing_milestones_proxy"
        else:
            schedule_entries = _straight_line_schedule(contract, start_date, end_date)
            method = "straight_line"

        if not schedule_entries and contract.total_value and not is_placeholder_total_value(contract.total_value):
            schedule_entries = [
                {
                    "month": "unscheduled",
                    "period": "unscheduled",
                    "description": "Contract value with no extracted schedule yet",
                    "amount": round(float(contract.total_value), 2),
                    "recognized": False,
                    "milestone_id": None,
                    "milestone_type": "contract_value",
                    "due_date": None,
                    "status": "deferred",
                }
            ]
            method = "unscheduled_contract_value"

        if not schedule_entries:
            continue

        recognized = sum(entry["amount"] for entry in schedule_entries if entry.get("recognized"))
        total_value_base = (
            float(contract.total_value)
            if contract.total_value is not None and not is_placeholder_total_value(contract.total_value)
            else sum(entry["amount"] for entry in schedule_entries)
        )
        deferred = max(total_value_base - recognized, 0.0)
        label = labels.get(contract.id, {})
        customer_name = pick_first_non_placeholder(
            [
                label.get("customer_name"),
                _clean_text(contract.party_b),
                _clean_text(contract.party_a),
            ],
            is_placeholder_customer,
        )
        contract_name = pick_first_non_placeholder(
            [label.get("contract_name"), _clean_text(contract.title)],
            is_placeholder_contract_name,
        )

        schedules.append(
            {
                "contract_id": contract.id,
                "contract_title": contract_name or "Untitled Contract",
                "contract_name": contract_name or "Untitled Contract",
                "customer_name": customer_name,
                "contract_type": contract.contract_type,
                "party_b": customer_name,
                "total_value": round(total_value_base, 2),
                "currency": contract.currency or "USD",
                "recognized": round(recognized, 2),
                "deferred": round(deferred, 2),
                "method": method,
                "entries": schedule_entries,
            }
        )

        total_recognized += recognized
        total_deferred += deferred

    return {
        "schedules": schedules,
        "summary": {
            "total_contracts": len(schedules),
            "total_recognized": round(total_recognized, 2),
            "total_deferred": round(total_deferred, 2),
        },
    }


async def get_billing_schedule(
    db: AsyncSession,
    tenant_id: str,
    contract_id: Optional[str] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    status: Optional[str] = None,
    visible_contract_ids: Optional[set[str] | list[str]] = None,
) -> dict:
    """Return billing schedule rows across all visible contracts."""
    q = select(Contract).where(Contract.tenant_id == tenant_id)
    if visible_contract_ids is not None:
        visible_ids = [cid for cid in visible_contract_ids if cid]
        if not visible_ids:
            return {"rows": [], "summary": {"total_rows": 0, "total_contracts": 0, "total_amount": 0.0}}
        q = q.where(Contract.id.in_(visible_ids))
    if contract_id:
        q = q.where(Contract.id == contract_id)

    contract_result = await db.execute(q.order_by(Contract.created_at.desc()))
    contracts = contract_result.scalars().all()
    if not contracts:
        return {"rows": [], "summary": {"total_rows": 0, "total_contracts": 0, "total_amount": 0.0}}

    contract_ids = [c.id for c in contracts]
    contract_by_id = {c.id: c for c in contracts}
    labels = await _resolve_contract_labels(db, tenant_id, contracts)

    m_query = select(Milestone).where(
        Milestone.tenant_id == tenant_id,
        Milestone.contract_id.in_(contract_ids),
        Milestone.milestone_type == "billing",
    )
    if status:
        m_query = m_query.where(Milestone.status == status)
    milestone_result = await db.execute(m_query)
    milestones = milestone_result.scalars().all()

    rows: list[dict] = []
    contract_ids_with_billing: set[str] = set()
    for milestone in sorted(milestones, key=lambda x: x.due_date or date.max):
        if milestone.due_date and start_date and milestone.due_date < start_date:
            continue
        if milestone.due_date and end_date and milestone.due_date > end_date:
            continue

        contract = contract_by_id.get(milestone.contract_id)
        if not contract:
            continue
        contract_ids_with_billing.add(contract.id)
        label = labels.get(contract.id, {})
        customer_name = pick_first_non_placeholder(
            [label.get("customer_name"), _clean_text(contract.party_b), _clean_text(contract.party_a)],
            is_placeholder_customer,
        )
        contract_name = pick_first_non_placeholder(
            [label.get("contract_name"), _clean_text(contract.title)],
            is_placeholder_contract_name,
        )

        rows.append(
            {
                "contract_id": contract.id,
                "customer_name": customer_name,
                "contract_name": contract_name or "Untitled Contract",
                "contract_type": contract.contract_type,
                "billing_item": milestone.title,
                "description": milestone.description,
                "due_date": milestone.due_date.isoformat() if milestone.due_date else None,
                "amount": round(float(milestone.amount), 2) if milestone.amount is not None else None,
                "currency": milestone.currency or contract.currency or "USD",
                "status": milestone.status,
                "payment_terms": scrub_text_if_placeholder(contract.payment_terms, is_placeholder_payment_terms),
                "milestone_id": milestone.id,
            }
        )

    # Fallback rows for contracts without extracted billing milestones.
    for contract in contracts:
        if contract.id in contract_ids_with_billing:
            continue
        sanitized_payment_terms = scrub_text_if_placeholder(contract.payment_terms, is_placeholder_payment_terms)
        has_real_total_value = contract.total_value is not None and not is_placeholder_total_value(contract.total_value)
        if not sanitized_payment_terms and not has_real_total_value:
            continue
        label = labels.get(contract.id, {})
        customer_name = pick_first_non_placeholder(
            [label.get("customer_name"), _clean_text(contract.party_b), _clean_text(contract.party_a)],
            is_placeholder_customer,
        )
        contract_name = pick_first_non_placeholder(
            [label.get("contract_name"), _clean_text(contract.title)],
            is_placeholder_contract_name,
        )
        rows.append(
            {
                "contract_id": contract.id,
                "customer_name": customer_name,
                "contract_name": contract_name or "Untitled Contract",
                "contract_type": contract.contract_type,
                "billing_item": "Payment Terms",
                "description": sanitized_payment_terms or "Billing schedule not yet extracted",
                "due_date": None,
                "amount": round(float(contract.total_value), 2) if has_real_total_value else None,
                "currency": contract.currency or "USD",
                "status": "pending",
                "payment_terms": sanitized_payment_terms,
                "milestone_id": None,
            }
        )

    total_amount = sum((row.get("amount") or 0.0) for row in rows)
    total_contracts = len({row["contract_id"] for row in rows})

    return {
        "rows": rows,
        "summary": {
            "total_rows": len(rows),
            "total_contracts": total_contracts,
            "total_amount": round(total_amount, 2),
        },
    }


async def export_revenue_csv(
    db: AsyncSession,
    tenant_id: str,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    visible_contract_ids: Optional[set[str] | list[str]] = None,
) -> str:
    """Export revenue recognition schedule as CSV."""
    data = await get_revenue_recognition(
        db,
        tenant_id,
        start_date=start_date,
        end_date=end_date,
        visible_contract_ids=visible_contract_ids,
    )

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "Customer Name",
            "Contract Name",
            "Contract Type",
            "Contract ID",
            "Method",
            "Period",
            "Description",
            "Amount",
            "Recognized",
            "Due Date",
            "Status",
        ]
    )

    for schedule in data["schedules"]:
        for entry in schedule["entries"]:
            writer.writerow(
                [
                    schedule.get("customer_name") or "",
                    schedule.get("contract_name") or schedule.get("contract_title") or "",
                    schedule.get("contract_type") or "",
                    schedule.get("contract_id") or "",
                    schedule.get("method") or "",
                    entry.get("period") or entry.get("month") or "",
                    entry.get("description") or "",
                    entry.get("amount") or 0,
                    "Yes" if entry.get("recognized") else "No",
                    entry.get("due_date") or "",
                    entry.get("status") or "",
                ]
            )

    return output.getvalue()


async def export_billing_csv(
    db: AsyncSession,
    tenant_id: str,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    visible_contract_ids: Optional[set[str] | list[str]] = None,
) -> str:
    """Export billing schedule rows as CSV."""
    data = await get_billing_schedule(
        db,
        tenant_id,
        start_date=start_date,
        end_date=end_date,
        visible_contract_ids=visible_contract_ids,
    )

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "Customer Name",
            "Contract Name",
            "Contract Type",
            "Contract ID",
            "Billing Item",
            "Due Date",
            "Amount",
            "Currency",
            "Status",
            "Payment Terms",
            "Description",
        ]
    )

    for row in data["rows"]:
        writer.writerow(
            [
                row.get("customer_name") or "",
                row.get("contract_name") or "",
                row.get("contract_type") or "",
                row.get("contract_id") or "",
                row.get("billing_item") or "",
                row.get("due_date") or "",
                row.get("amount") if row.get("amount") is not None else "",
                row.get("currency") or "",
                row.get("status") or "",
                row.get("payment_terms") or "",
                row.get("description") or "",
            ]
        )

    return output.getvalue()
