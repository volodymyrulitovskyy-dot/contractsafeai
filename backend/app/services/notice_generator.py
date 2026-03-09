"""Automated notice generator - termination, renewal opt-out, and contractual notices."""

import io
from datetime import date, timedelta
from typing import Optional
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.placeholder_data import (
    is_placeholder_contract_name,
    is_placeholder_customer,
    is_placeholder_expiration_date,
    pick_first_non_placeholder,
)
from app.models.contract import Contract
from app.models.obligation import Obligation


NOTICE_TEMPLATES = {
    "termination": """
NOTICE OF TERMINATION

Date: {date}

To: {recipient}
From: {sender}

RE: Termination of {contract_title}
Contract Reference: {contract_id}

Dear {recipient},

This letter serves as formal notice of termination of the above-referenced agreement
("{contract_title}"), effective as of {effective_date}, entered into between {party_a}
and {party_b}.

In accordance with the terms and conditions of the Agreement, {sender} hereby provides
notice of its intent to terminate the Agreement effective {termination_date}.

{notice_period_clause}

All obligations under the Agreement shall cease as of the termination date, except those
provisions that by their nature are intended to survive termination.

Please confirm receipt of this notice.

Sincerely,

{sender}
""",

    "renewal_optout": """
NOTICE OF NON-RENEWAL

Date: {date}

To: {recipient}
From: {sender}

RE: Non-Renewal of {contract_title}
Contract Reference: {contract_id}

Dear {recipient},

This letter serves as formal notice that {sender} does not intend to renew the
above-referenced agreement ("{contract_title}"), which is currently set to auto-renew.

The Agreement, effective as of {effective_date}, is scheduled to expire on {expiration_date}.
Per the terms of the Agreement, we are providing this notice of non-renewal {notice_days}
days prior to the expiration date.

{renewal_clause}

The Agreement shall expire on its current expiration date and will not be renewed for
any additional term.

Please confirm receipt of this notice.

Sincerely,

{sender}
""",

    "obligation_reminder": """
OBLIGATION REMINDER NOTICE

Date: {date}

To: {recipient}
From: {sender}

RE: Upcoming Obligation - {obligation_title}
Contract Reference: {contract_id} ({contract_title})

Dear {recipient},

This is a reminder regarding the following obligation under the above-referenced agreement:

Obligation: {obligation_title}
Description: {obligation_description}
Due Date: {due_date}
Type: {obligation_type}
Obligated Party: {obligated_party}

Please ensure this obligation is fulfilled by the due date.

Sincerely,

{sender}
""",
}


async def generate_notice(
    db: AsyncSession,
    tenant_id: str,
    contract_id: str,
    notice_type: str,
    sender_name: Optional[str] = None,
    custom_date: Optional[date] = None,
) -> dict:
    """Generate a contractual notice from template."""
    # Fetch contract
    result = await db.execute(
        select(Contract).where(
            Contract.id == contract_id,
            Contract.tenant_id == tenant_id,
        )
    )
    contract = result.scalar_one_or_none()
    if not contract:
        raise ValueError("Contract not found")

    today = custom_date or date.today()
    sender = sender_name or pick_first_non_placeholder([contract.party_a, contract.party_b], is_placeholder_customer) or "Organization"
    recipient = pick_first_non_placeholder([contract.party_b, contract.party_a], is_placeholder_customer) or "Counterparty"
    if notice_type == "termination":
        return _generate_termination(contract, sender, recipient, today)
    elif notice_type == "renewal_optout":
        return _generate_renewal_optout(contract, sender, recipient, today)
    elif notice_type == "obligation_reminder":
        return await _generate_obligation_reminders(db, tenant_id, contract, sender, recipient, today)
    else:
        raise ValueError(f"Unknown notice type: {notice_type}")


def _generate_termination(contract, sender: str, recipient: str, today: date) -> dict:
    """Generate termination notice."""
    contract_title = contract.title if not is_placeholder_contract_name(contract.title) else "Untitled Contract"
    notice_days = contract.notice_period_days or 30
    termination_date = today + timedelta(days=notice_days)

    if contract.notice_period_days:
        notice_clause = (
            f"As required by the Agreement, this notice is being provided with "
            f"{notice_days} days advance notice prior to the effective termination date."
        )
    else:
        notice_clause = (
            "This termination is effective immediately, or per the earliest "
            "date permitted under the Agreement."
        )

    content = NOTICE_TEMPLATES["termination"].format(
        date=today.strftime("%B %d, %Y"),
        recipient=recipient,
        sender=sender,
        contract_title=contract_title,
        contract_id=contract.id,
        party_a=contract.party_a or sender,
        party_b=contract.party_b or recipient,
        effective_date=contract.effective_date.strftime("%B %d, %Y") if contract.effective_date else "N/A",
        termination_date=termination_date.strftime("%B %d, %Y"),
        notice_period_clause=notice_clause,
    )

    return {
        "notice_type": "termination",
        "contract_id": contract.id,
        "contract_title": contract_title,
        "recipient": recipient,
        "termination_date": termination_date.isoformat(),
        "content": content.strip(),
    }


def _generate_renewal_optout(contract, sender: str, recipient: str, today: date) -> dict:
    """Generate renewal opt-out notice."""
    contract_title = contract.title if not is_placeholder_contract_name(contract.title) else "Untitled Contract"
    notice_days = contract.notice_period_days or 30
    expiration = contract.expiration_date

    if contract.renewal_term_months:
        renewal_clause = (
            f"The Agreement currently provides for automatic renewal for additional "
            f"{contract.renewal_term_months}-month terms. This notice serves to opt out "
            f"of any such automatic renewal."
        )
    else:
        renewal_clause = "This notice serves to opt out of any automatic renewal provisions."

    content = NOTICE_TEMPLATES["renewal_optout"].format(
        date=today.strftime("%B %d, %Y"),
        recipient=recipient,
        sender=sender,
        contract_title=contract_title,
        contract_id=contract.id,
        effective_date=contract.effective_date.strftime("%B %d, %Y") if contract.effective_date else "N/A",
        expiration_date=expiration.strftime("%B %d, %Y") if expiration else "N/A",
        notice_days=notice_days,
        renewal_clause=renewal_clause,
    )

    return {
        "notice_type": "renewal_optout",
        "contract_id": contract.id,
        "contract_title": contract_title,
        "recipient": recipient,
        "expiration_date": expiration.isoformat() if expiration else None,
        "content": content.strip(),
    }


async def _generate_obligation_reminders(
    db: AsyncSession,
    tenant_id: str,
    contract,
    sender: str,
    recipient: str,
    today: date,
) -> dict:
    """Generate obligation reminder notices for upcoming obligations."""
    contract_title = contract.title if not is_placeholder_contract_name(contract.title) else "Untitled Contract"
    result = await db.execute(
        select(Obligation).where(
            Obligation.contract_id == contract.id,
            Obligation.tenant_id == tenant_id,
            Obligation.status == "active",
        )
    )
    obligations = result.scalars().all()

    # Filter to upcoming obligations (within 30 days)
    upcoming = [
        o for o in obligations
        if o.due_date and today <= o.due_date <= today + timedelta(days=30)
    ]

    notices = []
    for ob in upcoming:
        content = NOTICE_TEMPLATES["obligation_reminder"].format(
            date=today.strftime("%B %d, %Y"),
            recipient=ob.obligated_party or recipient,
            sender=sender,
            obligation_title=ob.title,
            contract_id=contract.id,
            contract_title=contract_title,
            obligation_description=ob.description or "N/A",
            due_date=ob.due_date.strftime("%B %d, %Y"),
            obligation_type=ob.obligation_type or "General",
            obligated_party=ob.obligated_party or "Not specified",
        )

        notices.append({
            "obligation_id": ob.id,
            "obligation_title": ob.title,
            "due_date": ob.due_date.isoformat(),
            "content": content.strip(),
        })

    return {
        "notice_type": "obligation_reminder",
        "contract_id": contract.id,
        "contract_title": contract_title,
        "recipient": recipient,
        "notices": notices,
        "total_upcoming": len(notices),
    }


async def get_pending_notices(
    db: AsyncSession,
    tenant_id: str,
    days_ahead: int = 60,
    visible_contract_ids: Optional[set[str] | list[str]] = None,
) -> list[dict]:
    """Get contracts that need notices generated soon.

    Returns contracts approaching:
    - Expiration with auto-renewal (need opt-out notice)
    - Expiration within notice period
    - Obligations due within days_ahead
    """
    today = date.today()
    deadline = today + timedelta(days=days_ahead)

    query = select(Contract).where(
        Contract.tenant_id == tenant_id,
        Contract.status == "active",
        Contract.expiration_date != None,
        Contract.expiration_date <= deadline,
    )
    if visible_contract_ids is not None:
        visible_ids = [cid for cid in visible_contract_ids if cid]
        if not visible_ids:
            return []
        query = query.where(Contract.id.in_(visible_ids))

    result = await db.execute(query)
    contracts = result.scalars().all()

    pending = []
    for c in contracts:
        if is_placeholder_contract_name(c.title):
            # Skip synthetic placeholder contracts from notice generation lists.
            continue
        if is_placeholder_expiration_date(c.expiration_date):
            continue
        notice_deadline = c.expiration_date - timedelta(days=c.notice_period_days or 30)
        days_until_deadline = (notice_deadline - today).days
        counterparty = pick_first_non_placeholder([c.party_b, c.party_a], is_placeholder_customer)

        if days_until_deadline <= days_ahead:
            pending.append({
                "contract_id": c.id,
                "contract_title": c.title,
                "party_b": counterparty,
                "expiration_date": c.expiration_date.isoformat(),
                "notice_deadline": notice_deadline.isoformat(),
                "days_remaining": days_until_deadline,
                "auto_renew": c.auto_renew or False,
                "suggested_notice_type": "renewal_optout" if c.auto_renew else "termination",
                "urgency": "critical" if days_until_deadline <= 7 else "upcoming" if days_until_deadline <= 30 else "future",
            })

    return sorted(pending, key=lambda x: x["days_remaining"])
