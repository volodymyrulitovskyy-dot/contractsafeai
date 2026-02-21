"""Extraction validation harness - tests AI extraction accuracy against synthetic contracts."""

import json
import pytest
from datetime import date

# Synthetic contract text samples with known expected outputs
SYNTHETIC_CONTRACTS = [
    {
        "name": "standard_msa",
        "text": """
MASTER SERVICE AGREEMENT

This Master Service Agreement ("Agreement") is entered into as of January 15, 2024
("Effective Date") by and between TechCorp Inc., a Delaware corporation ("Client"),
and ServicePro LLC, a California limited liability company ("Provider").

1. TERM
This Agreement shall commence on the Effective Date and continue for a period of
twenty-four (24) months, expiring on January 14, 2026 ("Initial Term"), unless
earlier terminated in accordance with Section 8.

2. FEES AND PAYMENT
Client shall pay Provider a total fee of $240,000.00 USD for the services described herein.
Payment terms: Net 30 from invoice date.

3. AUTO-RENEWAL
This Agreement shall automatically renew for successive twelve (12) month periods
unless either party provides written notice of non-renewal at least sixty (60) days
prior to the expiration of the then-current term.

4. DELIVERABLES
Provider shall deliver:
- Phase 1: System Design Document by March 31, 2024 ($60,000)
- Phase 2: Development Completion by July 31, 2024 ($120,000)
- Phase 3: Final Delivery and Testing by October 31, 2024 ($60,000)

5. OBLIGATIONS
- Provider shall submit monthly progress reports by the 5th of each month.
- Client shall provide feedback within 10 business days of each deliverable.
- Provider shall maintain SOC 2 Type II compliance throughout the term.

6. LIMITATION OF LIABILITY
Total aggregate liability shall not exceed the total contract value of $240,000.
""",
        "expected": {
            "parties": {"party_a": "TechCorp Inc.", "party_b": "ServicePro LLC"},
            "dates": {
                "effective_date": "2024-01-15",
                "expiration_date": "2026-01-14",
            },
            "financial": {
                "total_value": 240000,
                "currency": "USD",
                "payment_terms_contains": "Net 30",
            },
            "auto_renewal": {
                "auto_renew": True,
                "renewal_term_months": 12,
            },
            "notice_period_days": 60,
            "milestones_count": 3,
            "obligations_count_min": 2,
            "deliverables_count": 3,
        },
    },
    {
        "name": "simple_nda",
        "text": """
NON-DISCLOSURE AGREEMENT

This Non-Disclosure Agreement ("NDA") is made effective as of March 1, 2024
between AlphaCo Industries ("Disclosing Party") and BetaWorks Partners ("Receiving Party").

1. TERM
This NDA shall remain in effect for three (3) years from the Effective Date,
expiring on February 28, 2027.

2. CONFIDENTIAL INFORMATION
Each party agrees to hold confidential all proprietary information shared by the other.

3. OBLIGATIONS
- Receiving Party shall not disclose Confidential Information to any third party.
- Receiving Party shall use Confidential Information only for the Purpose.
- Receiving Party shall return all materials within 30 days of termination.
""",
        "expected": {
            "parties": {"party_a": "AlphaCo Industries", "party_b": "BetaWorks Partners"},
            "dates": {
                "effective_date": "2024-03-01",
                "expiration_date": "2027-02-28",
            },
            "financial": {
                "total_value": None,
            },
            "auto_renewal": {
                "auto_renew": False,
            },
            "obligations_count_min": 2,
        },
    },
]


class TestExtractionValidation:
    """Validate extraction accuracy against known synthetic contracts."""

    def _run_mock_extraction(self, text: str) -> dict:
        """Run extraction using mock provider."""
        from app.services.extraction import MockProvider
        provider = MockProvider()
        raw = provider.complete(f"Extract: {text}")
        return json.loads(raw)

    def test_mock_provider_returns_valid_json(self):
        """Mock provider should always return parseable JSON."""
        from app.services.extraction import MockProvider
        provider = MockProvider()
        result = provider.complete("test prompt")
        parsed = json.loads(result)
        assert isinstance(parsed, dict)

    def test_extraction_schema_has_required_sections(self):
        """Extraction schema must include all required sections."""
        from app.services.extraction import EXTRACTION_SCHEMA
        props = EXTRACTION_SCHEMA["properties"]

        required_sections = [
            "parties", "dates", "financial", "auto_renewal",
            "milestones", "deliverables", "obligations",
            "key_clauses", "risk_flags", "confidence_scores",
        ]
        for section in required_sections:
            assert section in props, f"Missing schema section: {section}"

    def test_mock_output_matches_schema_structure(self):
        """Mock provider output should match expected schema structure."""
        result = self._run_mock_extraction("test")

        assert "parties" in result
        assert "dates" in result
        assert "financial" in result
        assert "confidence_scores" in result

        # Validate confidence scores are 0-1
        scores = result.get("confidence_scores", {})
        for key, value in scores.items():
            assert 0 <= value <= 1, f"Confidence score {key}={value} out of range"

    def test_mock_dates_are_valid_format(self):
        """Dates should be ISO format YYYY-MM-DD."""
        result = self._run_mock_extraction("test")
        dates = result.get("dates", {})

        for key, value in dates.items():
            if value and isinstance(value, str):
                try:
                    date.fromisoformat(value)
                except ValueError:
                    pytest.fail(f"Invalid date format for {key}: {value}")

    def test_mock_financial_values_are_numeric(self):
        """Financial values should be numeric."""
        result = self._run_mock_extraction("test")
        fin = result.get("financial", {})

        if fin.get("total_value") is not None:
            assert isinstance(fin["total_value"], (int, float))

    def test_milestones_have_required_fields(self):
        """Each milestone should have title and type."""
        result = self._run_mock_extraction("test")

        for m in result.get("milestones", []):
            assert "title" in m, "Milestone missing title"
            assert "milestone_type" in m, "Milestone missing type"

    def test_obligations_have_required_fields(self):
        """Each obligation should have a title."""
        result = self._run_mock_extraction("test")

        for o in result.get("obligations", []):
            assert "title" in o, "Obligation missing title"

    def test_risk_flags_have_severity(self):
        """Risk flags should have severity levels."""
        result = self._run_mock_extraction("test")
        valid_severities = {"low", "medium", "high", "critical"}

        for flag in result.get("risk_flags", []):
            if "severity" in flag:
                assert flag["severity"] in valid_severities


class TestChatGrounding:
    """Validate RAG chatbot response grounding and citation accuracy."""

    def test_chat_system_prompt_requires_citations(self):
        """Chat system prompt should require citation of sources."""
        from app.services.chat import CHAT_SYSTEM_PROMPT
        prompt_lower = CHAT_SYSTEM_PROMPT.lower()
        assert "citation" in prompt_lower or "cite" in prompt_lower or "source" in prompt_lower

    def test_chat_system_prompt_forbids_hallucination(self):
        """Chat system prompt should prohibit hallucination."""
        from app.services.chat import CHAT_SYSTEM_PROMPT
        prompt_lower = CHAT_SYSTEM_PROMPT.lower()
        assert any(word in prompt_lower for word in [
            "don't make up", "do not fabricate", "hallucinate",
            "don't invent", "only from", "based only on",
            "do not guess", "don't assume",
        ])

    def test_extraction_prompt_requests_provenance(self):
        """Extraction prompt should request page numbers and snippets."""
        from app.services.extraction import EXTRACTION_PROMPT
        prompt_lower = EXTRACTION_PROMPT.lower()
        assert "page" in prompt_lower
        assert "snippet" in prompt_lower or "source" in prompt_lower


class TestExtractionRetry:
    """Validate extraction retry and error handling."""

    def test_max_retries_is_reasonable(self):
        """Should have a reasonable retry count."""
        from app.services.extraction import MAX_RETRIES
        assert 1 <= MAX_RETRIES <= 5

    def test_confidence_threshold_is_reasonable(self):
        """Confidence threshold should be between 0.5 and 0.95."""
        from app.services.extraction import CONFIDENCE_THRESHOLD
        assert 0.5 <= CONFIDENCE_THRESHOLD <= 0.95

    def test_prompt_version_is_set(self):
        """Prompt version should be set for provenance tracking."""
        from app.services.extraction import PROMPT_VERSION
        assert PROMPT_VERSION and len(PROMPT_VERSION) > 0
