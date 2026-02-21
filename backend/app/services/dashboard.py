"""Renewal & Spend Intelligence Dashboard."""

from datetime import date, timedelta
from collections import defaultdict
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.contract import Contract
from app.models.milestone import Milestone
from app.models.deliverable import Deliverable


async def get_renewal_dashboard(db: AsyncSession, tenant_id: str) -> dict:
    """Renewal forecast timeline and auto-renewal detection."""
    result = await db.execute(
        select(Contract).where(
            Contract.tenant_id == tenant_id,
            Contract.status.in_(["active", "pending_review"]),
        )
    )
    contracts = result.scalars().all()

    renewals = []
    auto_renew_count = 0
    at_risk = []
    today = date.today()

    for c in contracts:
        if c.expiration_date:
            days_until = (c.expiration_date - today).days
            entry = {
                "contract_id": c.id,
                "title": c.title,
                "party_b": c.party_b,
                "expiration_date": str(c.expiration_date),
                "days_until_expiry": days_until,
                "auto_renew": c.auto_renew,
                "total_value": c.total_value,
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
        if c.expiration_date and c.expiration_date >= today:
            month_key = c.expiration_date.strftime("%Y-%m")
            forecast[month_key]["count"] += 1
            forecast[month_key]["value"] += c.total_value or 0

    return {
        "upcoming_renewals": renewals,
        "auto_renew_count": auto_renew_count,
        "at_risk": at_risk,
        "total_active": len(contracts),
        "renewal_forecast": dict(sorted(forecast.items())[:12]),
    }


async def get_spend_dashboard(db: AsyncSession, tenant_id: str) -> dict:
    """Aggregate spend by vendor and category."""
    result = await db.execute(
        select(Contract).where(
            Contract.tenant_id == tenant_id,
        )
    )
    contracts = result.scalars().all()

    # Spend by vendor (party_b)
    by_vendor = defaultdict(lambda: {"total": 0, "count": 0, "contracts": []})
    by_type = defaultdict(lambda: {"total": 0, "count": 0})
    total_spend = 0

    for c in contracts:
        value = c.total_value or 0
        total_spend += value
        vendor = c.party_b or "Unknown"
        by_vendor[vendor]["total"] += value
        by_vendor[vendor]["count"] += 1
        by_vendor[vendor]["contracts"].append({
            "id": c.id, "title": c.title, "value": value,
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


async def get_revenue_dashboard(db: AsyncSession, tenant_id: str) -> dict:
    """Revenue milestone schedule and timeline."""
    result = await db.execute(
        select(Milestone, Contract).join(
            Contract, Contract.id == Milestone.contract_id
        ).where(
            Milestone.tenant_id == tenant_id,
            Milestone.milestone_type.in_(["revenue", "billing"]),
        )
    )
    rows = result.all()

    timeline = []
    total_revenue = 0
    by_month = defaultdict(float)

    for milestone, contract in rows:
        entry = {
            "milestone_id": milestone.id,
            "title": milestone.title,
            "contract_id": contract.id,
            "contract_title": contract.title,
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
