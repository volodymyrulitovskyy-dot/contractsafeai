"""Renewal & Spend Intelligence Dashboard."""

from datetime import date, timedelta
from collections import defaultdict
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.placeholder_data import (
    is_placeholder_contract_name,
    is_placeholder_customer,
    is_placeholder_effective_date,
    is_placeholder_expiration_date,
    is_placeholder_payment_terms,
    is_placeholder_total_value,
    pick_first_non_placeholder,
)
from app.models.contract import Contract
from app.models.milestone import Milestone
from app.models.deliverable import Deliverable


async def get_renewal_dashboard(
    db: AsyncSession,
    tenant_id: str,
    visible_contract_ids: set[str] | list[str] | None = None,
) -> dict:
    """Renewal forecast timeline and auto-renewal detection."""
    query = select(Contract).where(
        Contract.tenant_id == tenant_id,
        Contract.status.in_(["active", "pending_review"]),
    )
    if visible_contract_ids is not None:
        visible_ids = [cid for cid in visible_contract_ids if cid]
        if not visible_ids:
            return {
                "upcoming_renewals": [],
                "auto_renew_count": 0,
                "at_risk": [],
                "total_active": 0,
                "renewal_forecast": {},
            }
        query = query.where(Contract.id.in_(visible_ids))

    result = await db.execute(query)
    contracts = result.scalars().all()

    renewals = []
    auto_renew_count = 0
    at_risk = []
    today = date.today()

    for c in contracts:
        is_legacy_identity = (
            is_placeholder_contract_name(c.title)
            or is_placeholder_customer(c.party_b)
            or is_placeholder_customer(c.party_a)
        )
        expiration_date = c.expiration_date
        if is_legacy_identity and is_placeholder_expiration_date(expiration_date):
            expiration_date = None

        if expiration_date:
            days_until = (expiration_date - today).days
            display_title = c.title if not is_placeholder_contract_name(c.title) else "Untitled Contract"
            display_customer = pick_first_non_placeholder([c.party_b, c.party_a], is_placeholder_customer)
            total_value = None
            if not (is_placeholder_total_value(c.total_value) and is_placeholder_payment_terms(c.payment_terms)):
                total_value = c.total_value
            entry = {
                "contract_id": c.id,
                "title": display_title,
                "party_b": display_customer,
                "expiration_date": str(expiration_date),
                "days_until_expiry": days_until,
                "auto_renew": c.auto_renew,
                "total_value": total_value,
                "notice_period_days": c.notice_period_days,
            }

            if c.auto_renew:
                auto_renew_count += 1
                # Check if notice window is closing
                if c.notice_period_days and days_until <= c.notice_period_days:
                    entry["alert"] = "Notice window closing"
                    at_risk.append(entry)

            if 0 <= days_until <= 90:
                renewals.append(entry)

    # Sort by expiry
    renewals.sort(key=lambda r: r["days_until_expiry"])

    # Monthly renewal forecast
    forecast = defaultdict(lambda: {"count": 0, "value": 0})
    for c in contracts:
        is_legacy_identity = (
            is_placeholder_contract_name(c.title)
            or is_placeholder_customer(c.party_b)
            or is_placeholder_customer(c.party_a)
        )
        expiration_date = c.expiration_date
        if is_legacy_identity and is_placeholder_expiration_date(expiration_date):
            expiration_date = None

        if expiration_date and expiration_date >= today:
            month_key = expiration_date.strftime("%Y-%m")
            forecast[month_key]["count"] += 1
            if not (is_placeholder_total_value(c.total_value) and is_placeholder_payment_terms(c.payment_terms)):
                forecast[month_key]["value"] += c.total_value or 0

    return {
        "upcoming_renewals": renewals,
        "auto_renew_count": auto_renew_count,
        "at_risk": at_risk,
        "total_active": len(contracts),
        "renewal_forecast": dict(sorted(forecast.items())[:12]),
    }


async def get_spend_dashboard(
    db: AsyncSession,
    tenant_id: str,
    visible_contract_ids: set[str] | list[str] | None = None,
) -> dict:
    """Aggregate spend by vendor and category."""
    query = select(Contract).where(
        Contract.tenant_id == tenant_id,
    )
    if visible_contract_ids is not None:
        visible_ids = [cid for cid in visible_contract_ids if cid]
        if not visible_ids:
            return {
                "total_spend": 0,
                "total_contracts": 0,
                "by_vendor": [],
                "by_type": {},
            }
        query = query.where(Contract.id.in_(visible_ids))

    result = await db.execute(query)
    contracts = result.scalars().all()

    # Spend by vendor (party_b)
    by_vendor = defaultdict(lambda: {"total": 0, "count": 0, "contracts": []})
    by_type = defaultdict(lambda: {"total": 0, "count": 0})
    total_spend = 0

    for c in contracts:
        value = 0 if (is_placeholder_total_value(c.total_value) and is_placeholder_payment_terms(c.payment_terms)) else (c.total_value or 0)
        total_spend += value
        vendor = pick_first_non_placeholder([c.party_b, c.party_a], is_placeholder_customer) or "Unknown"
        contract_title = c.title if not is_placeholder_contract_name(c.title) else "Untitled Contract"
        by_vendor[vendor]["total"] += value
        by_vendor[vendor]["count"] += 1
        by_vendor[vendor]["contracts"].append({
            "id": c.id, "title": contract_title, "value": value,
        })

        ctype = c.contract_type or "other"
        by_type[ctype]["total"] += value
        by_type[ctype]["count"] += 1

    # Sort by total spend
    top_vendors = sorted(
        [{"vendor": k, **v} for k, v in by_vendor.items()],
        key=lambda x: x["total"], reverse=True,
    )[:20]

    return {
        "total_spend": total_spend,
        "total_contracts": len(contracts),
        "by_vendor": top_vendors,
        "by_type": dict(by_type),
    }


async def get_revenue_dashboard(
    db: AsyncSession,
    tenant_id: str,
    visible_contract_ids: set[str] | list[str] | None = None,
) -> dict:
    """Revenue milestone schedule and timeline."""
    query = select(Milestone, Contract).join(
        Contract, Contract.id == Milestone.contract_id
    ).where(
        Milestone.tenant_id == tenant_id,
        Milestone.milestone_type.in_(["revenue", "billing"]),
    )
    if visible_contract_ids is not None:
        visible_ids = [cid for cid in visible_contract_ids if cid]
        if not visible_ids:
            return {
                "timeline": [],
                "total_revenue": 0,
                "by_month": {},
                "milestone_count": 0,
            }
        query = query.where(Contract.id.in_(visible_ids))

    result = await db.execute(query)
    rows = result.all()

    timeline = []
    total_revenue = 0
    by_month = defaultdict(float)

    for milestone, contract in rows:
        contract_title = contract.title if not is_placeholder_contract_name(contract.title) else "Untitled Contract"
        entry = {
            "milestone_id": milestone.id,
            "title": milestone.title,
            "contract_id": contract.id,
            "contract_title": contract_title,
            "due_date": str(milestone.due_date) if milestone.due_date else None,
            "amount": milestone.amount,
            "currency": milestone.currency,
            "status": milestone.status,
            "milestone_type": milestone.milestone_type,
        }
        timeline.append(entry)

        if milestone.amount:
            total_revenue += milestone.amount
            if milestone.due_date:
                month_key = milestone.due_date.strftime("%Y-%m")
                by_month[month_key] += milestone.amount

    timeline.sort(key=lambda t: t.get("due_date") or "9999-12-31")

    return {
        "timeline": timeline,
        "total_revenue": total_revenue,
        "by_month": dict(sorted(by_month.items())[:24]),
        "milestone_count": len(timeline),
    }
