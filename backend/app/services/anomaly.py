"""Contract Anomaly Detection Engine."""

import statistics
from typing import Optional
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.contract import Contract
from app.models.clause import ContractAnomaly, DataIntegrityCheck
from app.models.document import ContractDocument
from app.models.extraction import ExtractedField


async def detect_anomalies(db: AsyncSession, tenant_id: str, contract_id: str) -> dict:
    """Run all anomaly detection checks on a contract."""
    anomalies = []

    result = await db.execute(
        select(Contract).where(Contract.id == contract_id, Contract.tenant_id == tenant_id)
    )
    contract = result.scalar_one_or_none()
    if not contract:
        return {"anomalies": [], "score": 0}

    # Get all contracts for statistical comparison
    all_contracts = await db.execute(
        select(Contract).where(Contract.tenant_id == tenant_id, Contract.status != "draft")
    )
    all_contracts = all_contracts.scalars().all()

    # Check 1: Outlier liability/value
    values = [c.total_value for c in all_contracts if c.total_value]
    if values and contract.total_value:
        anomaly = _check_outlier_value(contract.total_value, values, "total_value")
        if anomaly:
            anomalies.append(anomaly)

    # Check 2: Unusual term length
    terms = []
    for c in all_contracts:
        if c.effective_date and c.expiration_date:
            delta = (c.expiration_date - c.effective_date).days
            terms.append(delta)
    if terms and contract.effective_date and contract.expiration_date:
        term_days = (contract.expiration_date - contract.effective_date).days
        anomaly = _check_outlier_value(term_days, terms, "term_length")
        if anomaly:
            anomalies.append(anomaly)

    # Check 3: Auto-renewal without adequate notice
    if contract.auto_renew and (not contract.notice_period_days or contract.notice_period_days < 30):
        anomalies.append({
            "anomaly_type": "auto_renewal_short_notice",
            "severity": "high",
            "description": f"Auto-renewal enabled with only {contract.notice_period_days or 0} days notice period",
            "anomaly_score": 0.8,
        })

    # Check 4: Expired without renewal
    from datetime import date
    if contract.expiration_date and contract.expiration_date < date.today() and contract.status == "active":
        anomalies.append({
            "anomaly_type": "expired_still_active",
            "severity": "medium",
            "description": "Contract is marked active but expiration date has passed",
            "anomaly_score": 0.6,
        })

    # Store anomalies
    for a in anomalies:
        db.add(ContractAnomaly(
            tenant_id=tenant_id,
            contract_id=contract_id,
            anomaly_type=a["anomaly_type"],
            severity=a["severity"],
            description=a["description"],
            anomaly_score=a["anomaly_score"],
        ))

    overall_score = sum(a["anomaly_score"] for a in anomalies) / max(len(anomalies), 1)

    return {
        "anomalies": anomalies,
        "anomaly_count": len(anomalies),
        "overall_score": round(overall_score, 3),
    }


async def run_integrity_checks(db: AsyncSession, tenant_id: str, contract_id: str) -> dict:
    """Run data quality and consistency checks."""
    checks = []

    result = await db.execute(
        select(Contract).where(Contract.id == contract_id, Contract.tenant_id == tenant_id)
    )
    contract = result.scalar_one_or_none()
    if not contract:
        return {"checks": [], "integrity_score": 0}

    # Check: Has documents
    doc_result = await db.execute(
        select(func.count()).where(
            ContractDocument.contract_id == contract_id,
            ContractDocument.tenant_id == tenant_id,
        )
    )
    doc_count = doc_result.scalar()
    checks.append({
        "check_type": "has_documents",
        "status": "pass" if doc_count > 0 else "fail",
        "message": f"Contract has {doc_count} document(s)" if doc_count > 0 else "No documents attached",
    })

    # Check: Has parties
    checks.append({
        "check_type": "has_parties",
        "status": "pass" if contract.party_a and contract.party_b else "warning",
        "message": "Both parties identified" if contract.party_a and contract.party_b else "Missing party information",
    })

    # Check: Has dates
    checks.append({
        "check_type": "has_dates",
        "status": "pass" if contract.effective_date else "warning",
        "message": "Effective date set" if contract.effective_date else "No effective date",
    })

    # Check: Date consistency
    if contract.effective_date and contract.expiration_date:
        if contract.effective_date > contract.expiration_date:
            checks.append({
                "check_type": "date_consistency",
                "status": "fail",
                "message": "Effective date is after expiration date",
            })
        else:
            checks.append({
                "check_type": "date_consistency",
                "status": "pass",
                "message": "Dates are consistent",
            })

    # Check: Value present
    checks.append({
        "check_type": "has_value",
        "status": "pass" if contract.total_value else "warning",
        "message": f"Total value: ${contract.total_value:,.2f}" if contract.total_value else "No contract value specified",
    })

    # Check: Documents all processed
    failed_result = await db.execute(
        select(func.count()).where(
            ContractDocument.contract_id == contract_id,
            ContractDocument.tenant_id == tenant_id,
            ContractDocument.processing_status == "failed",
        )
    )
    failed_count = failed_result.scalar()
    if failed_count > 0:
        checks.append({
            "check_type": "all_processed",
            "status": "fail",
            "message": f"{failed_count} document(s) failed processing",
        })

    # Store checks
    for c in checks:
        db.add(DataIntegrityCheck(
            tenant_id=tenant_id,
            contract_id=contract_id,
            check_type=c["check_type"],
            status=c["status"],
            message=c["message"],
            integrity_score=1.0 if c["status"] == "pass" else 0.5 if c["status"] == "warning" else 0.0,
        ))

    pass_count = sum(1 for c in checks if c["status"] == "pass")
    integrity_score = pass_count / len(checks) if checks else 0

    return {
        "checks": checks,
        "integrity_score": round(integrity_score, 3),
        "total_checks": len(checks),
        "passed": pass_count,
    }


def _check_outlier_value(value: float, population: list[float], field: str) -> Optional[dict]:
    """Check if a value is a statistical outlier (>2 std devs from mean)."""
    if len(population) < 5:
        return None
    mean = statistics.mean(population)
    stdev = statistics.stdev(population)
    if stdev == 0:
        return None
    z_score = abs(value - mean) / stdev
    if z_score > 2:
        return {
            "anomaly_type": f"outlier_{field}",
            "severity": "high" if z_score > 3 else "medium",
            "description": f"{field} value ({value}) is {z_score:.1f} standard deviations from the mean ({mean:.0f})",
            "anomaly_score": min(z_score / 5, 1.0),
            "details": {"value": value, "mean": mean, "stdev": stdev, "z_score": z_score},
        }
    return None
