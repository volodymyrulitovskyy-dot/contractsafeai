"""Tests for clause playbook deviation detection."""

import pytest
from app.services.playbook import compute_deviation_score, _cosine_similarity, _word_overlap_similarity


class TestDeviationScore:
    def test_identical_text_low_deviation(self):
        text = "The liability of each party shall be limited to the total contract value."
        result = compute_deviation_score(text, text)
        assert result["deviation_score"] < 0.1
        assert result["compliant"] is True

    def test_different_text_high_deviation(self):
        clause = "The provider accepts unlimited liability for all damages."
        preferred = "Liability shall be limited to the total contract value."
        result = compute_deviation_score(clause, preferred)
        assert result["deviation_score"] > 0.3

    def test_prohibited_language_detected(self):
        clause = "The provider accepts unlimited liability and waives all rights."
        preferred = "Liability shall be limited."
        prohibited = "unlimited liability\nwaives all rights"
        result = compute_deviation_score(clause, preferred, prohibited)
        assert result["prohibited_match"] is True
        assert len(result["prohibited_phrases_found"]) >= 1
        assert result["deviation_score"] >= 0.8

    def test_no_prohibited_language(self):
        clause = "Liability is capped at total contract value."
        preferred = "Liability limited to contract value."
        prohibited = "unlimited\nwaives all"
        result = compute_deviation_score(clause, preferred, prohibited)
        assert result["prohibited_match"] is False


class TestSimilarityFunctions:
    def test_cosine_similarity_identical(self):
        vec = [1.0, 0.0, 1.0]
        assert abs(_cosine_similarity(vec, vec) - 1.0) < 0.01

    def test_cosine_similarity_orthogonal(self):
        assert abs(_cosine_similarity([1, 0], [0, 1]) - 0.0) < 0.01

    def test_word_overlap_identical(self):
        text = "this is a test"
        assert _word_overlap_similarity(text, text) == 1.0

    def test_word_overlap_no_overlap(self):
        assert _word_overlap_similarity("foo bar", "baz qux") == 0.0

    def test_word_overlap_partial(self):
        sim = _word_overlap_similarity("liability limited contract", "liability capped agreement")
        assert 0.1 < sim < 0.5
