"""Clause Playbook Engine - deviation scoring and compliance checking."""

from typing import Optional
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.models.clause import ClauseLibrary, ClausePlaybook
from app.services.embeddings import get_embedding_provider


def compute_deviation_score(
    clause_text: str,
    preferred_text: str,
    prohibited_text: Optional[str] = None,
) -> dict:
    """
    Compute deviation between a detected clause and the playbook preferred language.

    Uses:
    1. Embedding similarity for semantic comparison
    2. Keyword overlap for structural similarity
    3. Prohibited language detection

    Returns: {score: float, compliant: bool, details: dict}
    """
    provider = get_embedding_provider()

    # Semantic similarity via embeddings
    try:
        clause_emb = provider.embed(clause_text)
        preferred_emb = provider.embed(preferred_text)
        semantic_sim = _cosine_similarity(clause_emb, preferred_emb)
    except Exception:
        semantic_sim = 0.5

    # Structural similarity via word overlap
    structural_sim = _word_overlap_similarity(clause_text, preferred_text)

    # Prohibited language check
    prohibited_match = False
    prohibited_details = []
    if prohibited_text:
        prohibited_phrases = [p.strip() for p in prohibited_text.split("\n") if p.strip()]
        clause_lower = clause_text.lower()
        for phrase in prohibited_phrases:
            if phrase.lower() in clause_lower:
                prohibited_match = True
                prohibited_details.append(phrase)

    # Combined score (0 = perfect match, 1 = full deviation)
    combined_sim = (semantic_sim * 0.6 + structural_sim * 0.4)
    deviation = 1.0 - combined_sim

    if prohibited_match:
        deviation = max(deviation, 0.8)

    compliant = deviation < 0.4 and not prohibited_match

    return {
        "deviation_score": round(deviation, 3),
        "compliant": compliant,
        "semantic_similarity": round(semantic_sim, 3),
        "structural_similarity": round(structural_sim, 3),
        "prohibited_match": prohibited_match,
        "prohibited_phrases_found": prohibited_details,
    }


async def check_contract_compliance(
    db: AsyncSession, tenant_id: str, contract_id: str
) -> dict:
    """Check all clauses in a contract against the tenant playbook."""
    # Get playbook entries
    result = await db.execute(
        select(ClausePlaybook).where(
            ClausePlaybook.tenant_id == tenant_id,
            ClausePlaybook.is_active == True,
        )
    )
    playbook_entries = {p.clause_type: p for p in result.scalars().all()}

    if not playbook_entries:
        return {"status": "no_playbook", "results": [], "compliance_rate": None}

    # Get contract clauses
    result = await db.execute(
        select(ClauseLibrary).where(
            ClauseLibrary.tenant_id == tenant_id,
            ClauseLibrary.contract_id == contract_id,
        )
    )
    clauses = result.scalars().all()

    results = []
    compliant_count = 0
    total_checked = 0

    for clause in clauses:
        playbook = playbook_entries.get(clause.clause_type)
        if not playbook or not playbook.preferred_language:
            continue

        total_checked += 1
        deviation = compute_deviation_score(
            clause.clause_text,
            playbook.preferred_language,
            playbook.prohibited_language,
        )

        if deviation["compliant"]:
            compliant_count += 1

        # Update clause record
        clause.playbook_deviation_score = deviation["deviation_score"]
        clause.compliant = deviation["compliant"]
        clause.deviation_details = deviation

        results.append({
            "clause_id": clause.id,
            "clause_type": clause.clause_type,
            "deviation_score": deviation["deviation_score"],
            "compliant": deviation["compliant"],
            "risk_level": _score_to_risk(deviation["deviation_score"]),
            "details": deviation,
        })

    compliance_rate = compliant_count / total_checked if total_checked > 0 else None

    return {
        "status": "checked",
        "results": results,
        "compliance_rate": compliance_rate,
        "total_checked": total_checked,
        "compliant_count": compliant_count,
    }


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    mag_a = sum(x ** 2 for x in a) ** 0.5
    mag_b = sum(x ** 2 for x in b) ** 0.5
    if mag_a == 0 or mag_b == 0:
        return 0.0
    return dot / (mag_a * mag_b)


def _word_overlap_similarity(text_a: str, text_b: str) -> float:
    words_a = set(text_a.lower().split())
    words_b = set(text_b.lower().split())
    if not words_a or not words_b:
        return 0.0
    intersection = words_a & words_b
    union = words_a | words_b
    return len(intersection) / len(union)


def _score_to_risk(deviation: float) -> str:
    if deviation < 0.2:
        return "low"
    elif deviation < 0.5:
        return "medium"
    return "high"
