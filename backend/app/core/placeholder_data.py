"""Legacy placeholder/mock data detection helpers."""

from __future__ import annotations

from datetime import date
import re

LEGACY_PLACEHOLDER_PARTY_A = {"acme corp", "acme corporation"}
LEGACY_PLACEHOLDER_PARTY_B = {"beta llc"}
LEGACY_PLACEHOLDER_CONTRACT_NAMES = {"master services agreement"}
LEGACY_PLACEHOLDER_PAYMENT_TERMS = {"net 30", "net30", "net-30"}
LEGACY_PLACEHOLDER_TOTAL_VALUE = 100000.0
LEGACY_PLACEHOLDER_EFFECTIVE_DATE = date(2023, 12, 31)
LEGACY_PLACEHOLDER_EXPIRATION_DATE = date(2025, 12, 30)

INVALID_PARTY_EXACT = {"-", "--", "n/a", "na", "none", "null", "unknown", "page 1 of 1"}
INVALID_PARTY_PHRASES = {
    "in such connection",
    "conditions or formation",
    "data recipient with",
    "one party may need",
    "to disclose",
    "confidential",
}
BLOCKED_PARTY_TOKENS = {"cse"}
GENERIC_PARTY_TOKENS = {
    "vendor",
    "customer",
    "party",
    "parties",
    "recipient",
    "disclosing",
    "receiving",
    "purpose",
}
LEGAL_ENTITY_SUFFIXES = {
    "llc",
    "inc",
    "incorporated",
    "corp",
    "corporation",
    "ltd",
    "limited",
    "co",
    "company",
    "group",
    "holdings",
    "lp",
    "llp",
    "plc",
    "trust",
    "partners",
}
NON_ENTITY_STOPWORDS = {
    "in",
    "such",
    "connection",
    "one",
    "party",
    "may",
    "need",
    "to",
    "the",
    "or",
    "this",
    "with",
    "of",
    "and",
    "for",
    "regarding",
    "agreement",
    "confidential",
    "recipient",
    "conditions",
    "formation",
    "program",
}

INVALID_CONTRACT_NAME_EXACT = {
    "-",
    "--",
    "n/a",
    "na",
    "none",
    "null",
    "unknown",
    "contract",
    "agreement",
    "nda",
    "msa",
    "sow",
    "order form",
    "amendment",
    "page 1 of 1",
}
INVALID_CONTRACT_NAME_PHRASES = {
    "in such connection",
    "one party may need",
    "conditions or formation",
    "data recipient with",
    "to disclose to the other",
}
CONTRACT_TITLE_HINTS = {
    "agreement",
    "contract",
    "amendment",
    "statement of work",
    "order form",
    "services",
    "nda",
    "msa",
    "sow",
    "purchase",
    "license",
}
CONTRACT_NAME_STOPWORDS = {
    "the",
    "and",
    "or",
    "in",
    "such",
    "connection",
    "one",
    "party",
    "may",
    "need",
    "to",
    "of",
    "with",
    "for",
    "this",
    "that",
}


def normalize_text(value: str | None) -> str:
    return (value or "").strip().lower()


def is_placeholder_customer(value: str | None) -> bool:
    normalized = normalize_text(value)
    return normalized in LEGACY_PLACEHOLDER_PARTY_B or normalized in LEGACY_PLACEHOLDER_PARTY_A


def is_valid_customer_vendor_name(value: str | None) -> bool:
    """
    Validate that a value looks like a real customer/vendor name
    (organization/counterparty), not OCR sentence fragments.
    """
    normalized = normalize_text(value)
    if not normalized:
        return False
    if normalized in INVALID_PARTY_EXACT:
        return False
    if normalized.startswith("page "):
        return False
    if any(fragment in normalized for fragment in INVALID_PARTY_PHRASES):
        return False

    tokens = re.findall(r"[A-Za-z0-9&']+", normalized)
    if not tokens:
        return False
    if len(tokens) > 8:
        return False
    if any(len(token) > 40 for token in tokens):
        return False
    if any(token in BLOCKED_PARTY_TOKENS for token in tokens):
        return False

    has_legal_suffix = any(token in LEGAL_ENTITY_SUFFIXES for token in tokens)
    has_generic_role_tokens = any(token in GENERIC_PARTY_TOKENS for token in tokens)
    if has_generic_role_tokens and not has_legal_suffix:
        return False
    stopword_count = sum(1 for token in tokens if token in NON_ENTITY_STOPWORDS)
    if not has_legal_suffix and stopword_count >= 2:
        return False
    if not has_legal_suffix and len(tokens) >= 5:
        return False
    return True


def is_placeholder_contract_name(value: str | None) -> bool:
    return normalize_text(value) in LEGACY_PLACEHOLDER_CONTRACT_NAMES


def is_valid_contract_name(value: str | None) -> bool:
    """
    Validate that a contract name looks like a title and not OCR/body-text noise.
    """
    normalized = normalize_text(value)
    if not normalized:
        return False
    if normalized in LEGACY_PLACEHOLDER_CONTRACT_NAMES:
        return False
    if normalized in INVALID_CONTRACT_NAME_EXACT:
        return False
    if normalized.startswith(("page ", "section ", "article ")):
        return False
    if re.match(r"^page\s+\d+\s*(?:of\s+\d+)?$", normalized):
        return False
    if any(fragment in normalized for fragment in INVALID_CONTRACT_NAME_PHRASES):
        return False
    if normalized.startswith(("this ", "whereas ", "between ", "by and between ")):
        return False

    tokens = re.findall(r"[A-Za-z0-9&']+", normalized)
    if len(tokens) < 2 or len(tokens) > 18:
        return False

    hint_present = any(hint in normalized for hint in CONTRACT_TITLE_HINTS)
    stopword_count = sum(1 for token in tokens if token in CONTRACT_NAME_STOPWORDS)
    if not hint_present and len(tokens) >= 7:
        return False
    if not hint_present and stopword_count / max(len(tokens), 1) >= 0.5:
        return False

    return True


def is_placeholder_payment_terms(value: str | None) -> bool:
    return normalize_text(value) in LEGACY_PLACEHOLDER_PAYMENT_TERMS


def is_placeholder_total_value(value: float | int | None) -> bool:
    if value is None:
        return False
    try:
        return abs(float(value) - LEGACY_PLACEHOLDER_TOTAL_VALUE) < 0.01
    except Exception:
        return False


def is_placeholder_effective_date(value: date | None) -> bool:
    return value == LEGACY_PLACEHOLDER_EFFECTIVE_DATE


def is_placeholder_expiration_date(value: date | None) -> bool:
    return value == LEGACY_PLACEHOLDER_EXPIRATION_DATE


def pick_first_non_placeholder(
    candidates: list[str | None],
    predicate,
) -> str | None:
    for candidate in candidates:
        if not candidate:
            continue
        value = str(candidate).strip()
        if not value:
            continue
        if predicate(value):
            continue
        return value
    return None


def scrub_text_if_placeholder(value: str | None, predicate) -> str | None:
    if not value:
        return None
    if predicate(value):
        return None
    cleaned = str(value).strip()
    return cleaned or None
