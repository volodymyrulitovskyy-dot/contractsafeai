"""AI extraction pipeline - deterministic JSON extraction with provenance."""

import json
import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.extraction import ExtractionRun, ExtractedField
from app.models.milestone import Milestone
from app.models.deliverable import Deliverable
from app.models.obligation import Obligation
from app.models.contract import Contract
from app.models.review import ReviewTask
from app.services.audit import log_audit_event_sync

settings = get_settings()

EXTRACTION_SCHEMA = {
    "type": "object",
    "properties": {
        "parties": {
            "type": "object",
            "properties": {
                "party_a": {"type": "string"},
                "party_b": {"type": "string"},
            },
        },
        "dates": {
            "type": "object",
            "properties": {
                "effective_date": {"type": "string", "format": "date"},
                "expiration_date": {"type": "string", "format": "date"},
                "renewal_date": {"type": "string", "format": "date"},
                "notice_period_days": {"type": "integer"},
            },
        },
        "financial": {
            "type": "object",
            "properties": {
                "total_value": {"type": "number"},
                "currency": {"type": "string"},
                "payment_terms": {"type": "string"},
            },
        },
        "auto_renewal": {
            "type": "object",
            "properties": {
                "auto_renew": {"type": "boolean"},
                "renewal_term_months": {"type": "integer"},
            },
        },
        "milestones": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "description": {"type": "string"},
                    "milestone_type": {"type": "string", "enum": ["billing", "revenue", "delivery"]},
                    "due_date": {"type": "string", "format": "date"},
                    "amount": {"type": "number"},
                    "currency": {"type": "string"},
                    "source_page": {"type": "integer"},
                    "source_snippet": {"type": "string"},
                },
                "required": ["title", "milestone_type"],
            },
        },
        "deliverables": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "description": {"type": "string"},
                    "unit_type": {"type": "string"},
                    "quantity": {"type": "number"},
                    "unit_price": {"type": "number"},
                    "total_price": {"type": "number"},
                    "due_date": {"type": "string", "format": "date"},
                    "source_page": {"type": "integer"},
                    "source_snippet": {"type": "string"},
                },
                "required": ["title"],
            },
        },
        "obligations": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "description": {"type": "string"},
                    "obligated_party": {"type": "string"},
                    "obligation_type": {"type": "string"},
                    "due_date": {"type": "string", "format": "date"},
                    "recurring": {"type": "boolean"},
                    "frequency": {"type": "string"},
                    "source_page": {"type": "integer"},
                    "source_snippet": {"type": "string"},
                },
                "required": ["title"],
            },
        },
        "key_clauses": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "clause_type": {"type": "string"},
                    "summary": {"type": "string"},
                    "risk_level": {"type": "string", "enum": ["low", "medium", "high"]},
                    "source_page": {"type": "integer"},
                    "source_snippet": {"type": "string"},
                },
            },
        },
        "risk_flags": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "flag": {"type": "string"},
                    "severity": {"type": "string", "enum": ["low", "medium", "high", "critical"]},
                    "explanation": {"type": "string"},
                    "source_page": {"type": "integer"},
                },
            },
        },
        "confidence_scores": {
            "type": "object",
            "properties": {
                "overall": {"type": "number", "minimum": 0, "maximum": 1},
                "parties": {"type": "number", "minimum": 0, "maximum": 1},
                "dates": {"type": "number", "minimum": 0, "maximum": 1},
                "financial": {"type": "number", "minimum": 0, "maximum": 1},
            },
        },
    },
}

PROMPT_VERSION = "v1.0.0"

EXTRACTION_PROMPT = """You are a contract analysis AI. Extract structured data from the following contract document.

INSTRUCTIONS:
1. Extract ALL fields according to the JSON schema below.
2. For every field, note the page number and a short source snippet.
3. If a field is not found, omit it.
4. Dates must be YYYY-MM-DD format.
5. Financial amounts as numbers without currency symbols.
6. Provide confidence scores between 0 and 1 for each section.
7. Flag risky clauses (unlimited liability, auto-renewal without notice, IP assignment, etc.)

OUTPUT: Return ONLY valid JSON. No markdown, no explanation.

JSON Schema:
{schema}

DOCUMENT TEXT:
{document_text}
"""

REPAIR_PROMPT = """The previous output was invalid JSON. Error: {error}

Original output:
{output}

Fix the JSON and return ONLY valid JSON.
"""


class LLMProvider:
    def complete(self, prompt: str, max_tokens: int = 4096) -> str:
        raise NotImplementedError


class AnthropicProvider(LLMProvider):
    def __init__(self):
        import anthropic
        self.client = anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY)

    def complete(self, prompt: str, max_tokens: int = 4096) -> str:
        response = self.client.messages.create(
            model=settings.LLM_MODEL,
            max_tokens=max_tokens,
            temperature=settings.LLM_TEMPERATURE,
            messages=[{"role": "user", "content": prompt}],
        )
        return response.content[0].text


class OpenAIProvider(LLMProvider):
    def __init__(self):
        import openai
        self.client = openai.OpenAI(api_key=settings.OPENAI_API_KEY)

    def complete(self, prompt: str, max_tokens: int = 4096) -> str:
        response = self.client.chat.completions.create(
            model="gpt-4o",
            max_tokens=max_tokens,
            temperature=settings.LLM_TEMPERATURE,
            messages=[{"role": "user", "content": prompt}],
        )
        return response.choices[0].message.content


class MockProvider(LLMProvider):
    def complete(self, prompt: str, max_tokens: int = 4096) -> str:
        return json.dumps({
            "parties": {"party_a": "Acme Corp", "party_b": "Beta LLC"},
            "dates": {
                "effective_date": "2024-01-01",
                "expiration_date": "2025-12-31",
            },
            "financial": {
                "total_value": 100000,
                "currency": "USD",
                "payment_terms": "Net 30",
            },
            "auto_renewal": {"auto_renew": False},
            "milestones": [{
                "title": "Phase 1 Delivery",
                "milestone_type": "delivery",
                "due_date": "2024-06-30",
                "amount": 50000,
                "source_page": 3,
                "source_snippet": "Phase 1 shall be delivered by June 30, 2024",
            }],
            "deliverables": [{
                "title": "Software Development Services",
                "unit_type": "hours",
                "quantity": 1000,
                "unit_price": 100,
                "total_price": 100000,
                "source_page": 2,
                "source_snippet": "1000 hours of development at $100/hr",
            }],
            "obligations": [{
                "title": "Monthly Progress Report",
                "obligated_party": "Beta LLC",
                "obligation_type": "reporting",
                "recurring": True,
                "frequency": "monthly",
                "source_page": 5,
                "source_snippet": "Provider shall submit monthly progress reports",
            }],
            "key_clauses": [{
                "clause_type": "limitation_of_liability",
                "summary": "Liability limited to total contract value",
                "risk_level": "low",
                "source_page": 8,
                "source_snippet": "Total liability shall not exceed the total contract value",
            }],
            "risk_flags": [],
            "confidence_scores": {
                "overall": 0.85,
                "parties": 0.95,
                "dates": 0.90,
                "financial": 0.80,
            },
        })


def get_llm_provider() -> LLMProvider:
    if settings.LLM_PROVIDER == "anthropic" and settings.ANTHROPIC_API_KEY:
        return AnthropicProvider()
    elif settings.LLM_PROVIDER == "openai" and settings.OPENAI_API_KEY:
        return OpenAIProvider()
    return MockProvider()


CONFIDENCE_THRESHOLD = 0.7
MAX_RETRIES = 2


def run_extraction(
    db: Session,
    document_id: str,
    contract_id: str,
    tenant_id: str,
    document_text: str,
) -> dict:
    """Run full extraction pipeline with retry and validation."""
    llm = get_llm_provider()
    model_name = settings.LLM_MODEL if settings.LLM_PROVIDER != "mock" else "mock-v1"

    run = ExtractionRun(
        tenant_id=tenant_id,
        contract_id=contract_id,
        document_id=document_id,
        model_provider=settings.LLM_PROVIDER,
        model_name=model_name,
        prompt_version=PROMPT_VERSION,
        status="running",
        started_at=datetime.now(timezone.utc),
    )
    db.add(run)
    db.flush()

    parsed = None
    raw_output = None
    last_error = None

    for attempt in range(MAX_RETRIES + 1):
        try:
            if attempt == 0:
                prompt = EXTRACTION_PROMPT.format(
                    schema=json.dumps(EXTRACTION_SCHEMA, indent=2),
                    document_text=document_text[:50000],
                )
            else:
                prompt = REPAIR_PROMPT.format(
                    error=str(last_error),
                    output=raw_output[:10000] if raw_output else "",
                )

            raw_output = llm.complete(prompt)
            run.retry_count = attempt

            clean = raw_output.strip()
            if clean.startswith("```"):
                clean = clean.split("\n", 1)[1]
                if clean.endswith("```"):
                    clean = clean[:-3]
            clean = clean.strip()

            parsed = json.loads(clean)
            break
        except (json.JSONDecodeError, Exception) as e:
            last_error = e
            continue

    if parsed is None:
        run.status = "failed"
        run.error_message = f"Failed after {MAX_RETRIES + 1} attempts: {str(last_error)}"
        run.completed_at = datetime.now(timezone.utc)
        db.flush()

        review = ReviewTask(
            tenant_id=tenant_id,
            contract_id=contract_id,
            document_id=document_id,
            review_type="low_confidence_extraction",
            priority="high",
            title=f"Extraction failed for document {document_id[:8]}",
            description=run.error_message,
        )
        db.add(review)
        db.flush()
        return {"status": "failed", "error": run.error_message}

    run.raw_output = raw_output
    run.parsed_output = parsed
    run.completed_at = datetime.now(timezone.utc)

    confidence_scores = parsed.get("confidence_scores", {})
    run.confidence_score = confidence_scores.get("overall", 0.5)

    contract = db.query(Contract).filter(Contract.id == contract_id).first()
    if contract and parsed:
        _apply_extraction_to_contract(db, contract, parsed, run, tenant_id, document_id)

    if run.confidence_score and run.confidence_score < CONFIDENCE_THRESHOLD:
        review = ReviewTask(
            tenant_id=tenant_id,
            contract_id=contract_id,
            document_id=document_id,
            review_type="low_confidence_extraction",
            priority="medium",
            title=f"Low confidence extraction ({run.confidence_score:.0%})",
            description="Please review extracted fields.",
            context={"confidence_scores": confidence_scores},
        )
        db.add(review)

    run.status = "completed" if run.confidence_score >= CONFIDENCE_THRESHOLD else "partial"
    db.flush()

    log_audit_event_sync(
        db, tenant_id, None, "extraction_completed",
        "extraction_run", run.id,
        {"confidence": run.confidence_score, "model": model_name},
    )

    return {
        "status": run.status,
        "extraction_run_id": run.id,
        "confidence": run.confidence_score,
    }


def _apply_extraction_to_contract(db, contract, parsed, run, tenant_id, document_id):
    """Apply parsed data to contract and related models."""
    parties = parsed.get("parties", {})
    if parties.get("party_a"):
        contract.party_a = parties["party_a"]
        _store_field(db, run, tenant_id, contract.id, document_id, "party_a",
                     parties["party_a"], confidence=parsed.get("confidence_scores", {}).get("parties"))
    if parties.get("party_b"):
        contract.party_b = parties["party_b"]
        _store_field(db, run, tenant_id, contract.id, document_id, "party_b",
                     parties["party_b"], confidence=parsed.get("confidence_scores", {}).get("parties"))

    dates = parsed.get("dates", {})
    for df in ["effective_date", "expiration_date", "renewal_date"]:
        if dates.get(df):
            setattr(contract, df, dates[df])
            _store_field(db, run, tenant_id, contract.id, document_id, df,
                         str(dates[df]), field_type="date",
                         confidence=parsed.get("confidence_scores", {}).get("dates"))
    if dates.get("notice_period_days"):
        contract.notice_period_days = dates["notice_period_days"]

    fin = parsed.get("financial", {})
    if fin.get("total_value"):
        contract.total_value = fin["total_value"]
    if fin.get("currency"):
        contract.currency = fin["currency"]
    if fin.get("payment_terms"):
        contract.payment_terms = fin["payment_terms"]

    ar = parsed.get("auto_renewal", {})
    if "auto_renew" in ar:
        contract.auto_renew = ar["auto_renew"]
    if ar.get("renewal_term_months"):
        contract.renewal_term_months = ar["renewal_term_months"]

    risk_flags = parsed.get("risk_flags", [])
    if risk_flags:
        severity_map = {"low": 0.2, "medium": 0.5, "high": 0.8, "critical": 1.0}
        scores = [severity_map.get(f.get("severity", "low"), 0.2) for f in risk_flags]
        contract.risk_score = sum(scores) / len(scores)

    for m in parsed.get("milestones", []):
        db.add(Milestone(
            tenant_id=tenant_id, contract_id=contract.id, document_id=document_id,
            title=m["title"], description=m.get("description"),
            milestone_type=m.get("milestone_type", "delivery"),
            due_date=m.get("due_date"), amount=m.get("amount"),
            currency=m.get("currency", "USD"),
            source_page=m.get("source_page"), source_snippet=m.get("source_snippet"),
            confidence=parsed.get("confidence_scores", {}).get("overall"),
        ))

    for d in parsed.get("deliverables", []):
        db.add(Deliverable(
            tenant_id=tenant_id, contract_id=contract.id, document_id=document_id,
            title=d["title"], description=d.get("description"),
            unit_type=d.get("unit_type"), quantity=d.get("quantity"),
            unit_price=d.get("unit_price"), total_price=d.get("total_price"),
            due_date=d.get("due_date"),
            source_page=d.get("source_page"), source_snippet=d.get("source_snippet"),
            confidence=parsed.get("confidence_scores", {}).get("overall"),
        ))

    for o in parsed.get("obligations", []):
        db.add(Obligation(
            tenant_id=tenant_id, contract_id=contract.id, document_id=document_id,
            title=o["title"], description=o.get("description"),
            obligated_party=o.get("obligated_party"),
            obligation_type=o.get("obligation_type"),
            due_date=o.get("due_date"), recurring=o.get("recurring", False),
            frequency=o.get("frequency"),
            source_page=o.get("source_page"), source_snippet=o.get("source_snippet"),
            confidence=parsed.get("confidence_scores", {}).get("overall"),
        ))

    for clause in parsed.get("key_clauses", []):
        _store_field(
            db, run, tenant_id, contract.id, document_id,
            f"clause_{clause.get('clause_type', 'unknown')}",
            clause.get("summary", ""),
            page_number=clause.get("source_page"),
            source_snippet=clause.get("source_snippet"),
            confidence=0.8,
        )

    db.flush()


def _store_field(
    db, run, tenant_id, contract_id, document_id,
    field_name, field_value, field_type="string",
    page_number=None, char_offset_start=None, char_offset_end=None,
    source_snippet=None, confidence=None,
):
    needs_review = confidence is not None and confidence < CONFIDENCE_THRESHOLD
    db.add(ExtractedField(
        tenant_id=tenant_id, extraction_run_id=run.id,
        contract_id=contract_id, document_id=document_id,
        field_name=field_name, field_value=field_value, field_type=field_type,
        page_number=page_number, char_offset_start=char_offset_start,
        char_offset_end=char_offset_end, source_snippet=source_snippet,
        confidence=confidence, needs_review=needs_review,
    ))
