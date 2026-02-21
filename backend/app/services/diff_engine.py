"""Negotiation Diff & Redline Intelligence Engine."""

import difflib
import json
from typing import Optional

from app.services.extraction import get_llm_provider
from app.core.config import get_settings

settings = get_settings()


def compute_document_diff(text_a: str, text_b: str) -> dict:
    """
    Compare two document versions and produce:
    1. Line-by-line diff
    2. Semantic change summary
    3. Risk-weighted changes
    """
    # Line diff
    lines_a = text_a.splitlines(keepends=True)
    lines_b = text_b.splitlines(keepends=True)

    differ = difflib.unified_diff(lines_a, lines_b, lineterm="")
    diff_lines = list(differ)

    # Compute change statistics
    additions = sum(1 for l in diff_lines if l.startswith("+") and not l.startswith("+++"))
    deletions = sum(1 for l in diff_lines if l.startswith("-") and not l.startswith("---"))
    total_lines = max(len(lines_a), len(lines_b))
    change_ratio = (additions + deletions) / total_lines if total_lines > 0 else 0

    # Extract changed sections
    changed_sections = _extract_changed_sections(lines_a, lines_b)

    # Risk-weight changes
    risk_weighted = _risk_weight_changes(changed_sections)

    return {
        "diff_lines": diff_lines[:1000],  # Limit output
        "statistics": {
            "additions": additions,
            "deletions": deletions,
            "total_lines": total_lines,
            "change_ratio": round(change_ratio, 3),
        },
        "changed_sections": changed_sections[:50],
        "risk_weighted_changes": risk_weighted,
    }


def generate_change_summary(text_a: str, text_b: str) -> dict:
    """Generate a plain English summary of changes using LLM."""
    llm = get_llm_provider()
    diff_result = compute_document_diff(text_a, text_b)

    prompt = f"""Compare these two contract versions and provide a concise summary of changes.

VERSION A (first 3000 chars):
{text_a[:3000]}

VERSION B (first 3000 chars):
{text_b[:3000]}

CHANGE STATISTICS:
- {diff_result['statistics']['additions']} lines added
- {diff_result['statistics']['deletions']} lines removed
- {diff_result['statistics']['change_ratio']:.1%} of document changed

Provide:
1. A plain English summary of key changes (3-5 bullet points)
2. Risk assessment of changes (low/medium/high)
3. Any changes to financial terms, dates, or liability

Format as JSON: {{"summary": [...], "risk_level": "...", "key_changes": [...]}}
"""

    try:
        result = llm.complete(prompt, max_tokens=1024)
        clean = result.strip()
        if clean.startswith("```"):
            clean = clean.split("\n", 1)[1]
            if clean.endswith("```"):
                clean = clean[:-3]
        parsed = json.loads(clean.strip())
        return {**diff_result, "ai_summary": parsed}
    except Exception:
        return {**diff_result, "ai_summary": {
            "summary": ["Unable to generate AI summary"],
            "risk_level": "unknown",
            "key_changes": [],
        }}


def _extract_changed_sections(lines_a: list, lines_b: list) -> list[dict]:
    """Extract contiguous changed sections."""
    matcher = difflib.SequenceMatcher(None, lines_a, lines_b)
    changes = []

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        changes.append({
            "type": tag,  # replace, insert, delete
            "old_text": "".join(lines_a[i1:i2])[:500],
            "new_text": "".join(lines_b[j1:j2])[:500],
            "old_range": [i1, i2],
            "new_range": [j1, j2],
        })

    return changes


HIGH_RISK_TERMS = [
    "liability", "indemnif", "termination", "penalty",
    "limitation", "warranty", "guarantee", "confidential",
    "non-compete", "intellectual property", "ip assignment",
    "governing law", "jurisdiction", "arbitration",
    "auto-renew", "price increase", "escalat",
]


def _risk_weight_changes(changed_sections: list[dict]) -> list[dict]:
    """Risk-weight each change based on legal significance."""
    weighted = []
    for section in changed_sections:
        combined_text = (section.get("old_text", "") + section.get("new_text", "")).lower()

        risk_flags = []
        for term in HIGH_RISK_TERMS:
            if term in combined_text:
                risk_flags.append(term)

        risk_level = "low"
        if len(risk_flags) >= 3:
            risk_level = "high"
        elif len(risk_flags) >= 1:
            risk_level = "medium"

        weighted.append({
            **section,
            "risk_level": risk_level,
            "risk_flags": risk_flags,
        })

    return weighted
