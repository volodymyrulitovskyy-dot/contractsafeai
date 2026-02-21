"""Tests for negotiation diff engine."""

import pytest
from app.services.diff_engine import compute_document_diff, _risk_weight_changes


class TestDocumentDiff:
    def test_identical_documents(self):
        text = "This is a contract.\nBetween two parties."
        result = compute_document_diff(text, text)
        assert result["statistics"]["additions"] == 0
        assert result["statistics"]["deletions"] == 0
        assert result["statistics"]["change_ratio"] == 0

    def test_added_content(self):
        text_a = "Line 1\nLine 2"
        text_b = "Line 1\nLine 2\nLine 3 added"
        result = compute_document_diff(text_a, text_b)
        assert result["statistics"]["additions"] > 0

    def test_removed_content(self):
        text_a = "Line 1\nLine 2\nLine 3"
        text_b = "Line 1\nLine 3"
        result = compute_document_diff(text_a, text_b)
        assert result["statistics"]["deletions"] > 0

    def test_changed_sections_detected(self):
        text_a = "Original liability clause: limited to $100,000"
        text_b = "New liability clause: unlimited liability accepted"
        result = compute_document_diff(text_a, text_b)
        assert len(result["changed_sections"]) > 0


class TestRiskWeighting:
    def test_high_risk_liability_change(self):
        sections = [{
            "type": "replace",
            "old_text": "Liability limited to contract value",
            "new_text": "Unlimited liability and indemnification required",
            "old_range": [0, 1],
            "new_range": [0, 1],
        }]
        weighted = _risk_weight_changes(sections)
        assert len(weighted) == 1
        assert weighted[0]["risk_level"] in ("medium", "high")
        assert len(weighted[0]["risk_flags"]) > 0

    def test_low_risk_typo_change(self):
        sections = [{
            "type": "replace",
            "old_text": "The company name is Acme Corp.",
            "new_text": "The company name is Acme Corporation.",
            "old_range": [0, 1],
            "new_range": [0, 1],
        }]
        weighted = _risk_weight_changes(sections)
        assert weighted[0]["risk_level"] == "low"

    def test_termination_clause_flagged(self):
        sections = [{
            "type": "replace",
            "old_text": "Termination with 90 days notice",
            "new_text": "Termination with 30 days notice and penalty clause",
            "old_range": [0, 1],
            "new_range": [0, 1],
        }]
        weighted = _risk_weight_changes(sections)
        assert any("termination" in f for f in weighted[0]["risk_flags"])
