"""Contract matching & canonicalization service."""

import re
from typing import Optional
from sqlalchemy import select, func, or_
from sqlalchemy.orm import Session

from app.models.contract import Contract
from app.models.document import ContractDocument
from app.models.review import ReviewTask
from app.schemas.events import ReviewRequiredEvent
from app.services.event_bus import publish_pipeline_event


def match_document_to_contract(
    db: Session,
    tenant_id: str,
    document_id: str,
    document_type: str,
    extracted_parties: dict,
    filename: str,
) -> Optional[str]:
    """
    Try to match a newly uploaded document to an existing contract.

    Strategy:
    1. Check filename similarity against existing documents
    2. Match by party names if extracted
    3. If amendment/SOW, try to find parent MSA
    4. If no match, create a new contract record
    5. If ambiguous, create a review task

    Returns contract_id.
    """
    party_a = extracted_parties.get("party_a", "")
    party_b = extracted_parties.get("party_b", "")

    candidates = []

    # Strategy 1: Filename-based matching
    # Strip common suffixes and look for similar filenames
    base_name = _normalize_filename(filename)
    existing_docs = (
        db.query(ContractDocument)
        .filter(ContractDocument.tenant_id == tenant_id)
        .filter(ContractDocument.contract_id.isnot(None))
        .all()
    )

    for doc in existing_docs:
        existing_base = _normalize_filename(doc.filename)
        similarity = _string_similarity(base_name, existing_base)
        if similarity > 0.6:
            candidates.append((doc.contract_id, similarity, "filename"))

    # Strategy 2: Party name matching
    if party_a or party_b:
        contracts = (
            db.query(Contract)
            .filter(Contract.tenant_id == tenant_id)
            .all()
        )
        for c in contracts:
            score = 0
            if party_a and c.party_a and _string_similarity(party_a.lower(), c.party_a.lower()) > 0.7:
                score += 0.5
            if party_b and c.party_b and _string_similarity(party_b.lower(), c.party_b.lower()) > 0.7:
                score += 0.5
            if score > 0:
                candidates.append((c.id, score, "parties"))

    # Strategy 3: For amendments/SOWs, find parent MSA
    if document_type in ("amendment", "SOW", "order_form") and candidates:
        # Prefer MSA type contracts
        msa_candidates = []
        for cid, score, method in candidates:
            contract = db.query(Contract).filter(Contract.id == cid).first()
            if contract and contract.contract_type == "MSA":
                msa_candidates.append((cid, score + 0.2, method))

        if msa_candidates:
            candidates = msa_candidates

    # Decide
    if not candidates:
        # Create new contract
        return _create_new_contract(db, tenant_id, document_type, party_a, party_b, filename)

    # Sort by score descending
    candidates.sort(key=lambda x: x[1], reverse=True)
    best_match = candidates[0]

    if best_match[1] >= 0.8:
        # High confidence match
        return best_match[0]
    elif best_match[1] >= 0.5:
        # Medium confidence - match but create review task
        _create_match_review(
            db, tenant_id, document_id, best_match[0],
            best_match[1], best_match[2], candidates
        )
        return best_match[0]
    else:
        # Low confidence - create new contract + review task
        new_contract_id = _create_new_contract(db, tenant_id, document_type, party_a, party_b, filename)
        _create_merge_review(db, tenant_id, document_id, new_contract_id, candidates)
        return new_contract_id


def check_duplicate(db: Session, tenant_id: str, file_hash: str, filename: str) -> Optional[str]:
    """
    Check if document is a duplicate by hash + tenant.
    Returns existing document_id if duplicate, None otherwise.
    """
    existing = (
        db.query(ContractDocument)
        .filter(
            ContractDocument.tenant_id == tenant_id,
            ContractDocument.file_hash == file_hash,
            ContractDocument.filename == filename,
        )
        .first()
    )
    return existing.id if existing else None


def _create_new_contract(
    db: Session, tenant_id: str, doc_type: str,
    party_a: str, party_b: str, filename: str,
) -> str:
    """Create a new contract record from document metadata."""
    title = _generate_title(filename, party_a, party_b, doc_type)
    contract = Contract(
        tenant_id=tenant_id,
        title=title,
        contract_type=doc_type if doc_type != "other" else None,
        status="pending_review",
        party_a=party_a or None,
        party_b=party_b or None,
    )
    db.add(contract)
    db.flush()
    return contract.id


def _generate_title(filename: str, party_a: str, party_b: str, doc_type: str) -> str:
    """Generate a readable contract title."""
    filename_title = _filename_title(filename)
    if filename_title:
        return filename_title

    normalized_type = (doc_type or "").strip().lower()
    type_label = {
        "msa": "MSA",
        "sow": "SOW",
        "amendment": "Amendment",
        "order_form": "Order Form",
        "nda": "NDA",
    }.get(normalized_type, "")

    if party_a and party_b and type_label:
        return f"{party_a} - {party_b} {type_label}"[:180]
    if party_a and party_b:
        return f"{party_a} - {party_b} Contract"[:180]
    if party_a and type_label:
        return f"{party_a} {type_label}"[:180]
    if party_a:
        return f"{party_a} Contract"[:180]
    if type_label:
        return f"Untitled {type_label}"[:180]

    return "Untitled Contract"


def _create_match_review(
    db: Session, tenant_id: str, document_id: str,
    matched_contract_id: str, confidence: float,
    method: str, all_candidates: list,
):
    review = ReviewTask(
        tenant_id=tenant_id,
        document_id=document_id,
        contract_id=matched_contract_id,
        review_type="matching",
        priority="medium",
        title=f"Verify document-contract match ({confidence:.0%} confidence)",
        description=f"Document was matched to contract via {method}. Please verify.",
        context={
            "confidence": confidence,
            "method": method,
            "alternatives": [
                {"contract_id": cid, "score": s, "method": m}
                for cid, s, m in all_candidates[:5]
            ],
        },
    )
    db.add(review)
    publish_pipeline_event(
        ReviewRequiredEvent(
            tenant_id=tenant_id,
            document_id=document_id,
            contract_id=matched_contract_id,
            review_type="matching",
            priority="medium",
            reason=f"Matching confidence {confidence:.2f} via {method}",
        )
    )


def _create_merge_review(
    db: Session, tenant_id: str, document_id: str,
    new_contract_id: str, candidates: list,
):
    if not candidates:
        return
    review = ReviewTask(
        tenant_id=tenant_id,
        document_id=document_id,
        contract_id=new_contract_id,
        review_type="merge_suggestion",
        priority="low",
        title="Possible duplicate contract - review merge",
        description="A new contract was created but similar contracts exist.",
        context={
            "similar_contracts": [
                {"contract_id": cid, "score": s, "method": m}
                for cid, s, m in candidates[:5]
            ],
        },
    )
    db.add(review)
    publish_pipeline_event(
        ReviewRequiredEvent(
            tenant_id=tenant_id,
            document_id=document_id,
            contract_id=new_contract_id,
            review_type="merge_suggestion",
            priority="low",
            reason="Potential duplicate contract candidates detected",
        )
    )


def _normalize_filename(filename: str) -> str:
    """Normalize filename for comparison."""
    name = filename.rsplit(".", 1)[0].lower()
    for char in "_-()[]{}":
        name = name.replace(char, " ")
    return " ".join(name.split())


_GENERIC_FILENAME_TOKENS = {
    "scan",
    "scanned",
    "document",
    "doc",
    "copy",
    "file",
    "upload",
    "version",
    "v1",
    "v2",
    "v3",
    "signed",
    "unsigned",
    "final",
    "draft",
    "img",
    "image",
    "page",
}
_ACRONYMS = {"msa", "sow", "nda", "po"}


def _filename_title(filename: str) -> str | None:
    if not filename:
        return None

    stem = filename.rsplit(".", 1)[0]
    stem = stem.split("/")[-1].split("\\")[-1]
    stem = re.sub(r"[_\-]+", " ", stem)
    stem = re.sub(r"\s+", " ", stem).strip()
    if not stem:
        return None

    normalized = stem.lower()
    if re.match(r"^page\s+\d+\s*(?:of\s+\d+)?$", normalized):
        return None

    raw_tokens = re.findall(r"[A-Za-z0-9&']+", stem)
    if not raw_tokens:
        return None

    meaningful_tokens = [
        token for token in raw_tokens
        if token.lower() not in _GENERIC_FILENAME_TOKENS
        and not token.isdigit()
    ]
    tokens = meaningful_tokens if len(meaningful_tokens) >= 2 else raw_tokens
    if len(tokens) < 2:
        return None

    rendered_tokens = []
    for token in tokens[:24]:
        lower = token.lower()
        if lower in _ACRONYMS:
            rendered_tokens.append(lower.upper())
        elif token.isupper() and len(token) <= 5:
            rendered_tokens.append(token)
        else:
            rendered_tokens.append(token.capitalize())
    title = " ".join(rendered_tokens).strip()
    if len(title) < 5:
        return None
    return title[:180]


def _string_similarity(a: str, b: str) -> float:
    """Simple Jaccard similarity on word tokens."""
    if not a or not b:
        return 0.0
    words_a = set(a.lower().split())
    words_b = set(b.lower().split())
    if not words_a or not words_b:
        return 0.0
    intersection = words_a & words_b
    union = words_a | words_b
    return len(intersection) / len(union) if union else 0.0

