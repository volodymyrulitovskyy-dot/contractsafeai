
"""AI extraction pipeline - deterministic JSON extraction with provenance."""

import copy
import json
import logging
import re
import time
from datetime import datetime, timezone

from jsonschema import Draft202012Validator, FormatChecker
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.placeholder_data import is_valid_contract_name
from app.core.text_safety import sanitize_text_for_storage
from app.models.contract import Contract
from app.models.deliverable import Deliverable
from app.models.extraction import ExtractedField, ExtractionRun
from app.models.milestone import Milestone
from app.models.obligation import Obligation
from app.models.review import ReviewTask
from app.schemas.events import ExtractionCompletedEvent, ReviewRequiredEvent
from app.services.audit import log_audit_event_sync
from app.services.event_bus import publish_pipeline_event
from app.services.extraction_profile import get_extraction_profile_sync

settings = get_settings()
_extraction_logger = logging.getLogger(__name__)

# LLM call retry configuration
LLM_RETRY_COUNT = 3
LLM_RETRY_BASE_DELAY = 2  # seconds
LLM_CALL_TIMEOUT = 120  # seconds


def _llm_call_with_retry(llm, prompt: str, max_tokens: int = 4096) -> str:
    """Call LLM with retry logic and exponential backoff.

    Retries up to LLM_RETRY_COUNT times with exponential backoff starting at
    LLM_RETRY_BASE_DELAY seconds. Logs each retry attempt for observability.
    """
    last_exc = None
    for attempt in range(LLM_RETRY_COUNT):
        try:
            result = llm.complete(prompt, max_tokens=max_tokens)
            return result
        except Exception as exc:
            last_exc = exc
            if attempt < LLM_RETRY_COUNT - 1:
                delay = LLM_RETRY_BASE_DELAY * (2 ** attempt)
                _extraction_logger.warning(
                    "LLM API call failed (attempt %d/%d), retrying in %ds: %s",
                    attempt + 1, LLM_RETRY_COUNT, delay, str(exc),
                )
                time.sleep(delay)
            else:
                _extraction_logger.error(
                    "LLM API call failed after %d attempts: %s",
                    LLM_RETRY_COUNT, str(exc),
                )
    raise last_exc


BASE_EXTRACTION_SCHEMA = {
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
        "contract_meta": {
            "type": "object",
            "properties": {
                "contract_name": {"type": "string"},
                "customer_name": {"type": "string"},
                "key_terms": {
                    "type": "array",
                    "items": {"type": "string"},
                },
                "liquidated_damages": {
                    "oneOf": [
                        {"type": "string"},
                        {
                            "type": "object",
                            "properties": {
                                "description": {"type": "string"},
                                "trigger": {"type": "string"},
                                "amount": {"type": "number"},
                                "currency": {"type": "string"},
                                "source_page": {"type": "integer"},
                                "source_snippet": {"type": "string"},
                            },
                        },
                    ]
                },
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
                    "milestone_type": {
                        "type": "string",
                        "enum": ["billing", "revenue", "delivery"],
                    },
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
                    "risk_level": {
                        "type": "string",
                        "enum": ["low", "medium", "high"],
                    },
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
                    "severity": {
                        "type": "string",
                        "enum": ["low", "medium", "high", "critical"],
                    },
                    "explanation": {"type": "string"},
                    "source_page": {"type": "integer"},
                },
            },
        },
        "additional_fields": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "field_key": {"type": "string"},
                    "value": {},
                    "field_type": {"type": "string"},
                    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                    "source_page": {"type": "integer"},
                    "source_snippet": {"type": "string"},
                },
                "required": ["field_key", "value"],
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

EXTRACTION_SCHEMA = copy.deepcopy(BASE_EXTRACTION_SCHEMA)

PROMPT_VERSION = "v1.2.0"

EXTRACTION_PROMPT = """You are a contract analysis AI. Extract structured data from the following contract document.

INSTRUCTIONS:
1. Extract ALL fields according to the JSON schema below.
2. For every field you can support with evidence, include page number and source snippet.
3. If a field is not found, omit it.
4. Dates must be YYYY-MM-DD format.
5. Financial amounts as numbers without currency symbols.
6. Provide confidence scores between 0 and 1 for each section.
7. Flag risky clauses (unlimited liability, auto-renewal without notice, IP assignment, etc.)
8. For configured capture fields below, map values into `additional_fields` using the exact `field_key`.

Configured Capture Fields:
{configured_fields}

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
    def __init__(self, model: str | None = None):
        import anthropic

        self.client = anthropic.Anthropic(
            api_key=settings.ANTHROPIC_API_KEY,
            timeout=LLM_CALL_TIMEOUT,
        )
        self._model = model or settings.ANTHROPIC_MODEL or "claude-sonnet-4-20250514"

    def complete(self, prompt: str, max_tokens: int = 4096) -> str:
        try:
            response = self.client.messages.create(
                model=self._model,
                max_tokens=max_tokens,
                temperature=settings.LLM_TEMPERATURE,
                messages=[{"role": "user", "content": prompt}],
            )
            return response.content[0].text
        except Exception as exc:
            _extraction_logger.error(
                "Anthropic API call failed (model=%s, max_tokens=%d): %s",
                self._model, max_tokens, str(exc),
            )
            raise


class OpenAIProvider(LLMProvider):
    def __init__(self):
        import openai

        self.client = openai.OpenAI(
            api_key=settings.OPENAI_API_KEY,
            timeout=LLM_CALL_TIMEOUT,
        )

    def complete(self, prompt: str, max_tokens: int = 4096) -> str:
        model_name = (settings.LLM_MODEL or "").strip() or "gpt-4o"
        try:
            response = self.client.chat.completions.create(
                model=model_name,
                max_tokens=max_tokens,
                temperature=settings.LLM_TEMPERATURE,
                messages=[{"role": "user", "content": prompt}],
            )
            return response.choices[0].message.content
        except Exception as exc:
            _extraction_logger.error(
                "OpenAI API call failed (model=%s, max_tokens=%d): %s",
                model_name, max_tokens, str(exc),
            )
            raise


LEGAL_ENTITY_RE = re.compile(
    r"([A-Z][A-Za-z0-9&.,'’/()\- ]{1,100}?"
    r"(?:LLC|L\.L\.C\.|Inc\.?|Incorporated|Corporation|Corp\.?|Ltd\.?|Limited|Company|Co\.?|"
    r"Trust|Partners?|Group|Holdings?|LP|L\.P\.|LLP|L\.L\.P\.))"
)
MONEY_RE = re.compile(r"(?i)(?:USD|US\$|\$)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)")
DATE_TOKEN_RE = re.compile(
    r"([A-Za-z]{3,9}\s+\d{1,2},\s*\d{4}|\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{2,4})"
)
CONTRACT_NAME_HINTS = (
    "agreement",
    "contract",
    "statement of work",
    "order form",
    "amendment",
    "services",
    "nda",
    "msa",
    "sow",
    "subscription",
    "license",
)


def _normalize_space(value: str) -> str:
    sanitized = sanitize_text_for_storage(value or "") or ""
    return re.sub(r"\s+", " ", sanitized.strip())


def _extract_after_marker(text: str, marker: str) -> str | None:
    idx = text.lower().find(marker.lower())
    if idx == -1:
        return None
    return text[idx + len(marker):].strip()


def _extract_document_text_from_prompt(prompt: str) -> str:
    for marker in (
        "DOCUMENT TEXT:",
        "Document text:",
        "Text (first 2000 chars):",
        "Extract:",
    ):
        extracted = _extract_after_marker(prompt, marker)
        if extracted is not None:
            return extracted
    return prompt


def _clean_party_name(value: str) -> str:
    cleaned = _normalize_space(value)
    cleaned = cleaned.strip(".,;:()[]{}\"'")
    cleaned = re.sub(r"^(?:by and between|between|and|the)\s+", "", cleaned, flags=re.IGNORECASE)
    if "," in cleaned:
        left = cleaned.split(",", 1)[0].strip()
        if left:
            cleaned = left
    return cleaned[:120]


def _extract_entity_candidates(text: str) -> list[str]:
    seen: set[str] = set()
    entities: list[str] = []
    for match in LEGAL_ENTITY_RE.finditer(text):
        candidate = _clean_party_name(match.group(1))
        if not candidate:
            continue
        key = candidate.lower()
        if key in seen:
            continue
        seen.add(key)
        entities.append(candidate)
    return entities


def _extract_parties(text: str) -> tuple[str | None, str | None]:
    between_match = re.search(
        r"(?is)\b(?:by and between|between)\s+(.{2,120}?)\s+(?:and|&)\s+(.{2,120}?)(?:\(|,|;|\.|\n|$)",
        text,
    )
    if between_match:
        party_a = _clean_party_name(between_match.group(1))
        party_b = _clean_party_name(between_match.group(2))
        if party_a and party_b:
            return party_a, party_b

    entities = _extract_entity_candidates(text)
    if len(entities) >= 2:
        return entities[0], entities[1]
    if len(entities) == 1:
        return entities[0], None
    return None, None


def _extract_first_date(value: str) -> str | None:
    match = DATE_TOKEN_RE.search(value or "")
    if not match:
        return None
    candidate = match.group(1).strip()
    for fmt in ("%B %d, %Y", "%b %d, %Y", "%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y"):
        try:
            parsed = datetime.strptime(candidate, fmt)
            if 1900 <= parsed.year <= 2100:
                return parsed.date().isoformat()
        except Exception:
            continue
    return None


def _extract_named_date(lines: list[str], keywords: tuple[str, ...]) -> str | None:
    for line in lines:
        lowered = line.lower()
        if any(keyword in lowered for keyword in keywords):
            found = _extract_first_date(line)
            if found:
                return found
    return None


def _parse_money_value(raw_value: str | None) -> float | None:
    if not raw_value:
        return None
    try:
        return float(raw_value.replace(",", ""))
    except Exception:
        return None


def _extract_money_values(text: str) -> list[float]:
    values: list[float] = []
    for match in MONEY_RE.finditer(text or ""):
        parsed = _parse_money_value(match.group(1))
        if parsed is not None:
            values.append(parsed)
    return values


def _extract_total_value(lines: list[str], full_text: str) -> float | None:
    for line in lines:
        lowered = line.lower()
        if "total" in lowered and any(token in lowered for token in ("value", "fee", "amount", "price", "consideration")):
            match = MONEY_RE.search(line)
            if match:
                return _parse_money_value(match.group(1))

    money_values = _extract_money_values(full_text)
    return max(money_values) if money_values else None


def _extract_payment_terms(lines: list[str], full_text: str) -> str | None:
    net_match = re.search(r"(?i)\bnet\s*(\d{1,3})\b", full_text)
    if net_match:
        return f"Net {net_match.group(1)}"

    for line in lines:
        lowered = line.lower()
        if "payment terms" in lowered or "invoice terms" in lowered:
            tail = line.split(":", 1)[-1].strip()
            return tail[:100] if tail else None

    return None


def _extract_notice_period_days(lines: list[str]) -> int | None:
    for line in lines:
        lowered = line.lower()
        if "notice" not in lowered and "non-renewal" not in lowered:
            continue
        match = re.search(r"(?i)(\d{1,3})\s*(?:day|days)", line)
        if match:
            return int(match.group(1))
    return None


def _extract_contract_name(lines: list[str]) -> str | None:
    ranked: list[tuple[int, int, str]] = []
    for idx, line in enumerate(lines[:40]):
        candidate = _normalize_space(line)
        if not is_valid_contract_name(candidate):
            continue

        lowered = candidate.lower()
        score = 0
        if any(hint in lowered for hint in CONTRACT_NAME_HINTS):
            score += 4
        if idx <= 2:
            score += 2
        elif idx <= 8:
            score += 1
        if 10 <= len(candidate) <= 120:
            score += 1

        ranked.append((score, -idx, candidate[:180]))

    if ranked:
        ranked.sort(reverse=True)
        return ranked[0][2]
    return None


def _extract_liquidated_damages(full_text: str) -> str | None:
    match = re.search(r"(?is)([^.\n]{0,140}\bliquidated damages\b[^.\n]{0,220})", full_text)
    if not match:
        return None
    return _normalize_space(match.group(1))


def _extract_milestones(lines: list[str]) -> list[dict]:
    milestones: list[dict] = []
    for line in lines:
        lowered = line.lower()
        if not any(token in lowered for token in ("milestone", "payment", "invoice", "installment", "revenue", "phase")):
            continue
        amount_match = MONEY_RE.search(line)
        if not amount_match:
            continue

        amount = _parse_money_value(amount_match.group(1))
        if amount is None:
            continue

        milestone_type = "delivery"
        if any(token in lowered for token in ("payment", "invoice", "installment", "billing")):
            milestone_type = "billing"
        elif "revenue" in lowered:
            milestone_type = "revenue"

        milestones.append(
            {
                "title": _normalize_space(re.sub(r"^\-\s*", "", line))[:120],
                "milestone_type": milestone_type,
                "due_date": _extract_first_date(line),
                "amount": amount,
                "currency": "USD" if "$" in line or "usd" in lowered else None,
                "source_snippet": _normalize_space(line)[:200],
            }
        )
        if len(milestones) >= 10:
            break
    return milestones


def _extract_deliverables(lines: list[str]) -> list[dict]:
    deliverables: list[dict] = []
    for line in lines:
        lowered = line.lower()
        if not any(token in lowered for token in ("deliver", "deliverable", "provide")):
            continue
        title = _normalize_space(re.sub(r"^\-\s*", "", line))
        if len(title) < 10:
            continue

        quantity = None
        unit_type = None
        quantity_match = re.search(r"(?i)(\d+(?:\.\d+)?)\s*(hours?|pentests?|subscriptions?|licenses?|users?)", line)
        if quantity_match:
            quantity = float(quantity_match.group(1))
            unit_type = quantity_match.group(2).lower()

        amount_match = MONEY_RE.search(line)
        total_price = _parse_money_value(amount_match.group(1)) if amount_match else None

        deliverables.append(
            {
                "title": title[:120],
                "description": title[:240],
                "unit_type": unit_type,
                "quantity": quantity,
                "total_price": total_price,
                "due_date": _extract_first_date(line),
                "source_snippet": title[:200],
            }
        )
        if len(deliverables) >= 10:
            break
    return deliverables


def _extract_obligations(lines: list[str], party_a: str | None, party_b: str | None) -> list[dict]:
    obligations: list[dict] = []
    for line in lines:
        lowered = line.lower()
        if not any(token in lowered for token in (" shall ", " must ", " agrees to ", " agree to ")):
            continue
        sentence = _normalize_space(re.sub(r"^\-\s*", "", line))
        if len(sentence) < 12:
            continue

        frequency = None
        recurring = False
        for token in ("daily", "weekly", "monthly", "quarterly", "annually", "yearly"):
            if token in lowered:
                recurring = True
                frequency = token
                break

        obligated_party = None
        if party_a and party_a.lower() in lowered:
            obligated_party = party_a
        elif party_b and party_b.lower() in lowered:
            obligated_party = party_b

        obligations.append(
            {
                "title": sentence[:120],
                "description": sentence[:240],
                "obligated_party": obligated_party,
                "obligation_type": "reporting" if "report" in lowered else "general",
                "due_date": _extract_first_date(line),
                "recurring": recurring,
                "frequency": frequency,
                "source_snippet": sentence[:200],
            }
        )
        if len(obligations) >= 12:
            break
    return obligations


def _extract_key_clauses_and_risks(full_text: str, auto_renew: bool, notice_period_days: int | None) -> tuple[list[dict], list[dict]]:
    lowered = full_text.lower()
    key_clauses: list[dict] = []
    risk_flags: list[dict] = []

    if "limitation of liability" in lowered or "liability shall not exceed" in lowered:
        key_clauses.append(
            {
                "clause_type": "limitation_of_liability",
                "summary": "Limitation of liability clause identified.",
                "risk_level": "low",
            }
        )

    if "indemnif" in lowered:
        key_clauses.append(
            {
                "clause_type": "indemnification",
                "summary": "Indemnification language identified.",
                "risk_level": "medium",
            }
        )

    if "governing law" in lowered or "governed by" in lowered:
        key_clauses.append(
            {
                "clause_type": "governing_law",
                "summary": "Governing law clause identified.",
                "risk_level": "low",
            }
        )

    if "unlimited liability" in lowered:
        risk_flags.append(
            {
                "flag": "Unlimited liability language",
                "severity": "high",
                "explanation": "Found language indicating potential unlimited liability exposure.",
            }
        )

    if auto_renew and notice_period_days is None:
        risk_flags.append(
            {
                "flag": "Auto-renewal notice window unclear",
                "severity": "medium",
                "explanation": "Auto-renewal appears present but no clear notice period was detected.",
            }
        )

    if "liquidated damages" in lowered:
        risk_flags.append(
            {
                "flag": "Liquidated damages clause",
                "severity": "medium",
                "explanation": "Liquidated damages may increase financial exposure if obligations are missed.",
            }
        )

    return key_clauses[:8], risk_flags[:8]


def _extract_additional_fields(full_text: str) -> list[dict]:
    fields: list[dict] = []

    governing_law = re.search(r"(?is)\bgoverned by(?: the laws of)?\s+([A-Za-z][A-Za-z ,]{2,60})", full_text)
    if governing_law:
        value = _normalize_space(governing_law.group(1)).strip(" .,:;")
        if value:
            fields.append(
                {
                    "field_key": "governing_law",
                    "value": value,
                    "field_type": "string",
                    "confidence": 0.8,
                    "source_snippet": _normalize_space(governing_law.group(0))[:200],
                }
            )

    return fields


def _mock_extraction_payload_from_text(document_text: str) -> dict:
    text = (document_text or "").strip()
    lines = [_normalize_space(line) for line in text.splitlines() if _normalize_space(line)]

    party_a, party_b = _extract_parties(text)
    effective_date = _extract_named_date(lines, ("effective date", "as of", "commencement date", "start date"))
    expiration_date = _extract_named_date(lines, ("expiration date", "expires", "expiring", "end date", "termination date"))
    renewal_date = _extract_named_date(lines, ("renewal date",))
    notice_period_days = _extract_notice_period_days(lines)

    total_value = _extract_total_value(lines, text)
    payment_terms = _extract_payment_terms(lines, text)
    currency = "USD" if ("$" in text or " usd" in text.lower()) else None

    auto_renew = bool(re.search(r"(?i)auto(?:matic(?:ally)?)?\s*renew", text))
    renewal_term_months = None
    if auto_renew:
        for line in lines:
            if "renew" not in line.lower():
                continue
            renewal_match = re.search(r"(?i)(\d{1,3})\s*(?:month|months)", line)
            if renewal_match:
                renewal_term_months = int(renewal_match.group(1))
                break

    contract_name = _extract_contract_name(lines)
    key_terms: list[str] = []
    for line in lines:
        lowered = line.lower()
        if any(token in lowered for token in ("term", "termination", "payment terms", "notice", "renew")):
            key_terms.append(line[:180])
        if len(key_terms) >= 6:
            break

    liquidated_damages = _extract_liquidated_damages(text)
    milestones = _extract_milestones(lines)
    deliverables = _extract_deliverables(lines)
    obligations = _extract_obligations(lines, party_a, party_b)
    key_clauses, risk_flags = _extract_key_clauses_and_risks(text, auto_renew, notice_period_days)
    additional_fields = _extract_additional_fields(text)

    parties_conf = 0.95 if party_a and party_b else 0.6 if (party_a or party_b) else 0.2
    dates_found = sum(bool(v) for v in (effective_date, expiration_date, renewal_date))
    dates_conf = min(0.95, 0.3 + 0.22 * dates_found)
    financial_found = sum(v is not None for v in (total_value, payment_terms))
    financial_conf = min(0.95, 0.3 + 0.25 * financial_found)
    overall = round(max(0.2, min(0.98, (parties_conf + dates_conf + financial_conf) / 3)), 2)

    payload = {
        "parties": {},
        "dates": {},
        "financial": {},
        "contract_meta": {},
        "auto_renewal": {"auto_renew": auto_renew},
        "milestones": milestones,
        "deliverables": deliverables,
        "obligations": obligations,
        "key_clauses": key_clauses,
        "risk_flags": risk_flags,
        "additional_fields": additional_fields,
        "confidence_scores": {
            "overall": overall,
            "parties": round(parties_conf, 2),
            "dates": round(dates_conf, 2),
            "financial": round(financial_conf, 2),
        },
    }

    if party_a:
        payload["parties"]["party_a"] = party_a
    if party_b:
        payload["parties"]["party_b"] = party_b

    if effective_date:
        payload["dates"]["effective_date"] = effective_date
    if expiration_date:
        payload["dates"]["expiration_date"] = expiration_date
    if renewal_date:
        payload["dates"]["renewal_date"] = renewal_date
    if notice_period_days is not None:
        payload["dates"]["notice_period_days"] = notice_period_days

    if total_value is not None:
        payload["financial"]["total_value"] = total_value
    if currency:
        payload["financial"]["currency"] = currency
    if payment_terms:
        payload["financial"]["payment_terms"] = payment_terms

    if contract_name:
        payload["contract_meta"]["contract_name"] = contract_name
    if party_b:
        payload["contract_meta"]["customer_name"] = party_b
    if key_terms:
        payload["contract_meta"]["key_terms"] = key_terms
    if liquidated_damages:
        payload["contract_meta"]["liquidated_damages"] = liquidated_damages
    if renewal_term_months is not None:
        payload["auto_renewal"]["renewal_term_months"] = renewal_term_months

    return payload


def _mock_classification_label(text: str) -> str:
    lowered = (text or "").lower()
    if "non-disclosure" in lowered or "nondisclosure" in lowered or " nda " in f" {lowered} ":
        return "nda"
    if "statement of work" in lowered or "scope of work" in lowered:
        return "sow"
    if "master service agreement" in lowered or "master services agreement" in lowered or " msa " in f" {lowered} ":
        return "msa"
    if "amendment" in lowered or "addendum" in lowered:
        return "amendment"
    if "order form" in lowered or "purchase order" in lowered:
        return "order_form"
    return "other"


def _mock_chat_response(prompt: str) -> str:
    context = ""
    if "DOCUMENT CONTEXT:" in prompt and "CONVERSATION HISTORY:" in prompt:
        context = prompt.split("DOCUMENT CONTEXT:", 1)[1].split("CONVERSATION HISTORY:", 1)[0]
    question = ""
    if "USER QUESTION:" in prompt and "ASSISTANT:" in prompt:
        question = prompt.split("USER QUESTION:", 1)[1].split("ASSISTANT:", 1)[0].strip()

    words = [w for w in re.findall(r"[A-Za-z]{4,}", question.lower()) if w not in {"what", "when", "where", "which", "about", "under", "shall"}]
    context_lines = [
        _normalize_space(line)
        for line in context.splitlines()
        if line.strip() and not line.strip().startswith("[Source")
    ]
    for word in words:
        for line in context_lines:
            if word in line.lower():
                return line[:300]

    return "I could not find this information in the available documents."


def _mock_diff_summary() -> str:
    return json.dumps(
        {
            "summary": [
                "Compared the two contract versions and identified textual changes.",
                "Review financial terms, liability, and termination language for business impact.",
            ],
            "risk_level": "medium",
            "key_changes": [
                "Text differences detected between the provided versions.",
            ],
        }
    )


class MockProvider(LLMProvider):
    def complete(self, prompt: str, max_tokens: int = 4096) -> str:
        prompt_lower = (prompt or "").lower()

        if "extract the two main party names from this contract" in prompt_lower:
            text = _extract_document_text_from_prompt(prompt)
            party_a, party_b = _extract_parties(text)
            return json.dumps({"party_a": party_a or "", "party_b": party_b or ""})

        if "classify this contract document into one of these types" in prompt_lower:
            text = _extract_document_text_from_prompt(prompt)
            return _mock_classification_label(text)

        if "compare these two contract versions" in prompt_lower and "format as json" in prompt_lower:
            return _mock_diff_summary()

        if "document context:" in prompt_lower and "user question:" in prompt_lower:
            return _mock_chat_response(prompt)

        text = _extract_document_text_from_prompt(prompt)
        return json.dumps(_mock_extraction_payload_from_text(text))


def get_llm_provider() -> LLMProvider:
    provider, _, _ = get_llm_provider_runtime()
    return provider


def _resolve_anthropic_model() -> str:
    """Return a valid Anthropic model, ignoring stale OpenAI defaults."""
    model = (settings.LLM_MODEL or "").strip()
    if not model or model.startswith("gpt-"):
        return settings.ANTHROPIC_MODEL or "claude-sonnet-4-20250514"
    return model


def resolve_llm_runtime() -> tuple[str, str]:
    """
    Resolve active LLM provider/model.
    Falls back to any available configured key before raising an error.
    """
    configured_provider = (settings.LLM_PROVIDER or "").strip().lower()
    openai_model = (settings.LLM_MODEL or "").strip() or "gpt-4o"

    if configured_provider == "anthropic" and settings.ANTHROPIC_API_KEY:
        return "anthropic", _resolve_anthropic_model()
    if configured_provider == "openai" and settings.OPENAI_API_KEY:
        return "openai", openai_model

    # Graceful fallback for misconfigured provider flag with a valid key present.
    if settings.ANTHROPIC_API_KEY:
        return "anthropic", _resolve_anthropic_model()
    if settings.OPENAI_API_KEY:
        return "openai", openai_model

    # Allow mock only in test environment; raise in all others.
    if settings.ENVIRONMENT == "test":
        return "mock", "mock-v1"

    raise ValueError(
        "No LLM API key configured. Set ANTHROPIC_API_KEY (recommended) or "
        "OPENAI_API_KEY in your environment variables."
    )


def get_llm_provider_runtime() -> tuple[LLMProvider, str, str]:
    provider_name, model_name = resolve_llm_runtime()
    if provider_name == "anthropic":
        return AnthropicProvider(model=model_name), provider_name, model_name
    if provider_name == "openai":
        return OpenAIProvider(), provider_name, model_name
    return MockProvider(), provider_name, model_name


def get_llm_runtime_info() -> dict:
    provider_name, model_name = resolve_llm_runtime()
    return {
        "provider": provider_name,
        "model": model_name,
        "configured_provider": (settings.LLM_PROVIDER or "mock").strip().lower(),
        "api_key_present": bool(settings.ANTHROPIC_API_KEY or settings.OPENAI_API_KEY),
        "using_mock": provider_name == "mock",
    }


CONFIDENCE_THRESHOLD = 0.7
MAX_RETRIES = 2


def _validate_extraction_json(payload: dict, schema: dict) -> tuple[bool, str | None]:
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    errors = sorted(validator.iter_errors(payload), key=lambda e: list(e.path))
    if not errors:
        return True, None

    parts: list[str] = []
    for err in errors[:5]:
        path = ".".join(str(p) for p in err.path) or "<root>"
        parts.append(f"{path}: {err.message}")
        _extraction_logger.warning(
            "Extraction schema validation error at '%s': %s (validator=%s, schema_path=%s)",
            path, err.message, err.validator,
            ".".join(str(p) for p in err.schema_path),
        )
    error_summary = "; ".join(parts)
    _extraction_logger.warning(
        "Extraction schema validation failed with %d error(s): %s",
        len(errors), error_summary,
    )
    return False, error_summary


def _normalize_field_key(value: str) -> str:
    normalized = re.sub(r"[^a-z0-9_]+", "_", (value or "").strip().lower())
    normalized = re.sub(r"_+", "_", normalized).strip("_")
    return normalized[:64]


def _serialize_configured_fields(profile: dict) -> str:
    lines: list[str] = []
    for field in profile.get("fields", []):
        if not field.get("enabled", True):
            continue
        lines.append(
            f"- {field.get('label', field.get('key', 'field'))} "
            f"(field_key={field.get('key')}, type={field.get('type', 'string')}): "
            f"{field.get('description', '')}"
        )

    tables = profile.get("tables", {})
    lines.append(
        "- Table capture toggles: "
        f"billing_milestones={bool(tables.get('billing_milestones', True))}, "
        f"revenue_milestones={bool(tables.get('revenue_milestones', True))}, "
        f"deliverables={bool(tables.get('deliverables', True))}, "
        f"obligations={bool(tables.get('obligations', True))}"
    )

    capture_notes = (profile.get("capture_notes") or "").strip()
    if capture_notes:
        lines.append(f"- Additional instructions: {capture_notes}")

    return "\n".join(lines) if lines else "- No extra configured fields."


def build_extraction_schema(profile: dict) -> dict:
    schema = copy.deepcopy(BASE_EXTRACTION_SCHEMA)
    tables = profile.get("tables", {}) if isinstance(profile, dict) else {}

    if not bool(tables.get("deliverables", True)):
        schema["properties"].pop("deliverables", None)
    if not bool(tables.get("obligations", True)):
        schema["properties"].pop("obligations", None)
    if not bool(tables.get("billing_milestones", True)) and not bool(
        tables.get("revenue_milestones", True)
    ):
        schema["properties"].pop("milestones", None)

    return schema


def run_extraction(
    db: Session,
    document_id: str,
    contract_id: str,
    tenant_id: str,
    document_text: str,
) -> dict:
    """Run full extraction pipeline with retry and validation."""
    llm, provider_name, model_name = get_llm_provider_runtime()

    profile = get_extraction_profile_sync(db, tenant_id)
    schema = build_extraction_schema(profile)
    configured_fields_text = _serialize_configured_fields(profile)

    run = ExtractionRun(
        tenant_id=tenant_id,
        contract_id=contract_id,
        document_id=document_id,
        model_provider=provider_name,
        model_name=model_name,
        prompt_version=PROMPT_VERSION,
        status="running",
        started_at=datetime.now(timezone.utc),
    )
    db.add(run)
    db.flush()

    parsed: dict | None = None
    raw_output = None
    last_error = None

    for attempt in range(MAX_RETRIES + 1):
        try:
            if attempt == 0:
                prompt = EXTRACTION_PROMPT.format(
                    schema=json.dumps(schema, indent=2),
                    configured_fields=configured_fields_text,
                    document_text=document_text[:50000],
                )
            else:
                prompt = REPAIR_PROMPT.format(
                    error=str(last_error),
                    output=raw_output[:10000] if raw_output else "",
                )

            raw_output = _llm_call_with_retry(llm, prompt)
            run.retry_count = attempt

            clean = raw_output.strip()
            if clean.startswith("```"):
                clean = clean.split("\n", 1)[1]
                if clean.endswith("```"):
                    clean = clean[:-3]
            clean = clean.strip()

            parsed = json.loads(clean)
            is_valid, validation_error = _validate_extraction_json(parsed, schema)
            if not is_valid:
                parsed = None
                last_error = ValueError(f"Schema validation failed: {validation_error}")
                continue
            break
        except json.JSONDecodeError as exc:
            last_error = exc
            _extraction_logger.warning(
                "Extraction JSON parse failed on attempt %d for document %s: %s (line %d, col %d)",
                attempt + 1, document_id, str(exc), exc.lineno, exc.colno,
            )
            continue
        except Exception as exc:
            last_error = exc
            _extraction_logger.warning(
                "Extraction failed on attempt %d for document %s: %s: %s",
                attempt + 1, document_id, type(exc).__name__, str(exc),
            )
            continue

    if parsed is None:
        run.status = "partial"
        run.error_message = f"Extraction output invalid after {MAX_RETRIES + 1} attempts: {str(last_error)}"
        run.raw_output = raw_output
        run.parsed_output = {"error": run.error_message}
        run.confidence_score = 0.0
        run.completed_at = datetime.now(timezone.utc)
        db.flush()

        review = ReviewTask(
            tenant_id=tenant_id,
            contract_id=contract_id,
            document_id=document_id,
            review_type="schema_validation_failed",
            priority="high",
            title=f"Extraction validation failed for document {document_id[:8]}",
            description=run.error_message,
            context={
                "retry_count": run.retry_count,
                "prompt_version": PROMPT_VERSION,
                "model_name": model_name,
            },
        )
        db.add(review)
        db.flush()
        publish_pipeline_event(
            ExtractionCompletedEvent(
                tenant_id=tenant_id,
                document_id=document_id,
                contract_id=contract_id,
                extraction_run_id=run.id,
                status=run.status,
                confidence=run.confidence_score,
                model_name=model_name,
                prompt_version=PROMPT_VERSION,
            )
        )
        publish_pipeline_event(
            ReviewRequiredEvent(
                tenant_id=tenant_id,
                document_id=document_id,
                contract_id=contract_id,
                review_type=review.review_type,
                priority=review.priority,
                reason=run.error_message or "Extraction output failed validation",
            )
        )
        return {"status": "partial", "error": run.error_message, "extraction_run_id": run.id}

    run.raw_output = raw_output
    run.parsed_output = parsed
    run.completed_at = datetime.now(timezone.utc)

    confidence_scores = parsed.get("confidence_scores", {})
    run.confidence_score = confidence_scores.get("overall", 0.5)

    contract = db.query(Contract).filter(Contract.id == contract_id).first()
    if contract and parsed:
        _apply_extraction_to_contract(
            db=db,
            contract=contract,
            parsed=parsed,
            run=run,
            tenant_id=tenant_id,
            document_id=document_id,
            profile=profile,
        )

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
        db.flush()
        publish_pipeline_event(
            ReviewRequiredEvent(
                tenant_id=tenant_id,
                document_id=document_id,
                contract_id=contract_id,
                review_type=review.review_type,
                priority=review.priority,
                reason=f"Extraction confidence below threshold ({run.confidence_score:.2f})",
            )
        )

    run.status = "completed" if run.confidence_score >= CONFIDENCE_THRESHOLD else "partial"
    db.flush()
    publish_pipeline_event(
        ExtractionCompletedEvent(
            tenant_id=tenant_id,
            document_id=document_id,
            contract_id=contract_id,
            extraction_run_id=run.id,
            status=run.status,
            confidence=run.confidence_score,
            model_name=model_name,
            prompt_version=PROMPT_VERSION,
        )
    )

    log_audit_event_sync(
        db,
        tenant_id,
        None,
        "extraction_completed",
        "extraction_run",
        run.id,
        {"confidence": run.confidence_score, "model": model_name},
    )

    return {
        "status": run.status,
        "extraction_run_id": run.id,
        "confidence": run.confidence_score,
    }


def _field_is_enabled(enabled_keys: set[str], key: str) -> bool:
    return _normalize_field_key(key) in enabled_keys


def _extract_liquidated_damages_value(liquidated_damages) -> tuple[str | None, int | None, str | None]:
    if isinstance(liquidated_damages, str):
        text_value = liquidated_damages.strip() or None
        return text_value, None, None
    if isinstance(liquidated_damages, dict):
        description = (liquidated_damages.get("description") or "").strip()
        trigger = (liquidated_damages.get("trigger") or "").strip()
        amount = liquidated_damages.get("amount")
        currency = (liquidated_damages.get("currency") or "").strip()

        parts = [description, trigger]
        if amount not in (None, ""):
            amount_text = str(amount)
            if currency:
                amount_text = f"{amount_text} {currency}".strip()
            parts.append(f"Amount: {amount_text}")

        merged = "\n".join([p for p in parts if p])
        page = liquidated_damages.get("source_page")
        snippet = liquidated_damages.get("source_snippet")
        return merged or None, page, snippet
    return None, None, None


def _apply_extraction_to_contract(
    db: Session,
    contract: Contract,
    parsed: dict,
    run: ExtractionRun,
    tenant_id: str,
    document_id: str,
    profile: dict,
):
    """Apply parsed data to contract and related models."""
    confidence_scores = parsed.get("confidence_scores", {})
    overall_confidence = confidence_scores.get("overall")
    enabled_field_keys = {
        _normalize_field_key(field.get("key", ""))
        for field in profile.get("fields", [])
        if field.get("enabled", True)
    }

    parties = parsed.get("parties", {})
    if parties.get("party_a"):
        contract.party_a = sanitize_text_for_storage(parties["party_a"])
        _store_field(
            db,
            run,
            tenant_id,
            contract.id,
            document_id,
            "party_a",
            parties["party_a"],
            confidence=confidence_scores.get("parties"),
        )
    if parties.get("party_b"):
        contract.party_b = sanitize_text_for_storage(parties["party_b"])
        _store_field(
            db,
            run,
            tenant_id,
            contract.id,
            document_id,
            "party_b",
            parties["party_b"],
            confidence=confidence_scores.get("parties"),
        )

    dates = parsed.get("dates", {})
    for df in ["effective_date", "expiration_date", "renewal_date"]:
        if dates.get(df):
            setattr(contract, df, dates[df])
            _store_field(
                db,
                run,
                tenant_id,
                contract.id,
                document_id,
                df,
                str(dates[df]),
                field_type="date",
                confidence=confidence_scores.get("dates"),
            )

    if dates.get("notice_period_days") is not None:
        contract.notice_period_days = dates["notice_period_days"]
        _store_field(
            db,
            run,
            tenant_id,
            contract.id,
            document_id,
            "notice_period_days",
            dates["notice_period_days"],
            field_type="number",
            confidence=confidence_scores.get("dates"),
        )

    fin = parsed.get("financial", {})
    if fin.get("total_value") is not None:
        contract.total_value = fin["total_value"]
        _store_field(
            db,
            run,
            tenant_id,
            contract.id,
            document_id,
            "total_value",
            fin["total_value"],
            field_type="number",
            confidence=confidence_scores.get("financial"),
        )
    if fin.get("currency"):
        contract.currency = sanitize_text_for_storage(fin["currency"])
        _store_field(
            db,
            run,
            tenant_id,
            contract.id,
            document_id,
            "currency",
            fin["currency"],
            confidence=confidence_scores.get("financial"),
        )
    if fin.get("payment_terms"):
        contract.payment_terms = sanitize_text_for_storage(fin["payment_terms"])
        _store_field(
            db,
            run,
            tenant_id,
            contract.id,
            document_id,
            "payment_terms",
            fin["payment_terms"],
            field_type="string",
            confidence=confidence_scores.get("financial"),
        )

    contract_meta = parsed.get("contract_meta", {})
    if _field_is_enabled(enabled_field_keys, "contract_name") and contract_meta.get("contract_name"):
        _store_field(
            db,
            run,
            tenant_id,
            contract.id,
            document_id,
            "contract_name",
            contract_meta.get("contract_name"),
            confidence=overall_confidence,
        )

    customer_name = contract_meta.get("customer_name")
    if _field_is_enabled(enabled_field_keys, "customer_name") and customer_name:
        _store_field(
            db,
            run,
            tenant_id,
            contract.id,
            document_id,
            "customer_name",
            customer_name,
            confidence=overall_confidence,
        )
        if not contract.party_b:
            contract.party_b = sanitize_text_for_storage(customer_name)

    key_terms = contract_meta.get("key_terms")
    if _field_is_enabled(enabled_field_keys, "key_terms") and key_terms:
        _store_field(
            db,
            run,
            tenant_id,
            contract.id,
            document_id,
            "key_terms",
            key_terms,
            field_type="json" if isinstance(key_terms, (list, dict)) else "string",
            confidence=overall_confidence,
        )

    liquidated_damages = contract_meta.get("liquidated_damages")
    ld_value, ld_page, ld_snippet = _extract_liquidated_damages_value(liquidated_damages)
    if _field_is_enabled(enabled_field_keys, "liquidated_damages") and ld_value:
        _store_field(
            db,
            run,
            tenant_id,
            contract.id,
            document_id,
            "liquidated_damages",
            ld_value,
            field_type="string",
            page_number=ld_page,
            source_snippet=ld_snippet,
            confidence=overall_confidence,
        )

    ar = parsed.get("auto_renewal", {})
    if "auto_renew" in ar:
        contract.auto_renew = ar["auto_renew"]
        _store_field(
            db,
            run,
            tenant_id,
            contract.id,
            document_id,
            "auto_renew",
            ar["auto_renew"],
            field_type="boolean",
            confidence=overall_confidence,
        )
    if ar.get("renewal_term_months"):
        contract.renewal_term_months = ar["renewal_term_months"]
        _store_field(
            db,
            run,
            tenant_id,
            contract.id,
            document_id,
            "renewal_term_months",
            ar["renewal_term_months"],
            field_type="number",
            confidence=overall_confidence,
        )

    risk_flags = parsed.get("risk_flags", [])
    if risk_flags:
        severity_map = {"low": 0.2, "medium": 0.5, "high": 0.8, "critical": 1.0}
        scores = [severity_map.get(flag.get("severity", "low"), 0.2) for flag in risk_flags]
        contract.risk_score = sum(scores) / len(scores)

    tables = profile.get("tables", {})
    keep_billing = bool(tables.get("billing_milestones", True))
    keep_revenue = bool(tables.get("revenue_milestones", True))
    keep_deliverables = bool(tables.get("deliverables", True))
    keep_obligations = bool(tables.get("obligations", True))

    db.query(Milestone).filter(
        Milestone.contract_id == contract.id,
        Milestone.document_id == document_id,
    ).delete(synchronize_session=False)
    db.query(Deliverable).filter(
        Deliverable.contract_id == contract.id,
        Deliverable.document_id == document_id,
    ).delete(synchronize_session=False)
    db.query(Obligation).filter(
        Obligation.contract_id == contract.id,
        Obligation.document_id == document_id,
    ).delete(synchronize_session=False)

    for milestone in parsed.get("milestones", []):
        milestone_type = (milestone.get("milestone_type") or "delivery").strip().lower()
        if milestone_type == "billing" and not keep_billing:
            continue
        if milestone_type == "revenue" and not keep_revenue:
            continue

        db.add(
            Milestone(
                tenant_id=tenant_id,
                contract_id=contract.id,
                document_id=document_id,
                title=sanitize_text_for_storage(milestone.get("title") or "Untitled milestone") or "Untitled milestone",
                description=sanitize_text_for_storage(milestone.get("description")),
                milestone_type=milestone_type,
                due_date=milestone.get("due_date"),
                amount=milestone.get("amount"),
                currency=sanitize_text_for_storage(milestone.get("currency", "USD")) or "USD",
                source_page=milestone.get("source_page"),
                source_snippet=sanitize_text_for_storage(milestone.get("source_snippet")),
                confidence=overall_confidence,
            )
        )

    if keep_deliverables:
        for deliverable in parsed.get("deliverables", []):
            db.add(
                Deliverable(
                    tenant_id=tenant_id,
                    contract_id=contract.id,
                    document_id=document_id,
                    title=sanitize_text_for_storage(deliverable.get("title") or "Untitled deliverable") or "Untitled deliverable",
                    description=sanitize_text_for_storage(deliverable.get("description")),
                    unit_type=sanitize_text_for_storage(deliverable.get("unit_type")),
                    quantity=deliverable.get("quantity"),
                    unit_price=deliverable.get("unit_price"),
                    total_price=deliverable.get("total_price"),
                    due_date=deliverable.get("due_date"),
                    source_page=deliverable.get("source_page"),
                    source_snippet=sanitize_text_for_storage(deliverable.get("source_snippet")),
                    confidence=overall_confidence,
                )
            )

    if keep_obligations:
        for obligation in parsed.get("obligations", []):
            db.add(
                Obligation(
                    tenant_id=tenant_id,
                    contract_id=contract.id,
                    document_id=document_id,
                    title=sanitize_text_for_storage(obligation.get("title") or "Untitled obligation") or "Untitled obligation",
                    description=sanitize_text_for_storage(obligation.get("description")),
                    obligated_party=sanitize_text_for_storage(obligation.get("obligated_party")),
                    obligation_type=sanitize_text_for_storage(obligation.get("obligation_type")),
                    due_date=obligation.get("due_date"),
                    recurring=obligation.get("recurring", False),
                    frequency=sanitize_text_for_storage(obligation.get("frequency")),
                    source_page=obligation.get("source_page"),
                    source_snippet=sanitize_text_for_storage(obligation.get("source_snippet")),
                    confidence=overall_confidence,
                )
            )

    for clause in parsed.get("key_clauses", []):
        _store_field(
            db,
            run,
            tenant_id,
            contract.id,
            document_id,
            f"clause_{clause.get('clause_type', 'unknown')}",
            clause.get("summary", ""),
            page_number=clause.get("source_page"),
            source_snippet=clause.get("source_snippet"),
            confidence=0.8,
        )

    for configured in parsed.get("additional_fields", []):
        if not isinstance(configured, dict):
            continue
        key = _normalize_field_key(configured.get("field_key"))
        if not key or key not in enabled_field_keys:
            continue

        value = configured.get("value")
        if value in (None, ""):
            continue

        field_type = str(configured.get("field_type") or "string").strip().lower()
        if field_type not in {"string", "long_text", "number", "date", "boolean", "json"}:
            field_type = "string"

        _store_field(
            db,
            run,
            tenant_id,
            contract.id,
            document_id,
            key,
            value,
            field_type="json" if isinstance(value, (list, dict)) else field_type,
            page_number=configured.get("source_page"),
            source_snippet=configured.get("source_snippet"),
            confidence=configured.get("confidence", overall_confidence),
        )

    db.flush()


def _stringify_field_value(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list)):
        return sanitize_text_for_storage(json.dumps(value, ensure_ascii=True)) or ""
    return sanitize_text_for_storage(str(value)) or ""


def _store_field(
    db,
    run,
    tenant_id,
    contract_id,
    document_id,
    field_name,
    field_value,
    field_type="string",
    page_number=None,
    char_offset_start=None,
    char_offset_end=None,
    source_snippet=None,
    confidence=None,
):
    needs_review = confidence is not None and confidence < CONFIDENCE_THRESHOLD
    db.add(
        ExtractedField(
            tenant_id=tenant_id,
            extraction_run_id=run.id,
            contract_id=contract_id,
            document_id=document_id,
            field_name=field_name,
            field_value=_stringify_field_value(field_value),
            field_type=field_type,
            page_number=page_number,
            char_offset_start=char_offset_start,
            char_offset_end=char_offset_end,
            source_snippet=sanitize_text_for_storage(source_snippet),
            confidence=confidence,
            needs_review=needs_review,
        )
    )
