"""Unit tests for matching service."""

import pytest
from app.services.matching import _normalize_filename, _string_similarity, _generate_title


class TestFilenameNormalization:
    def test_strip_extension(self):
        assert _normalize_filename("contract_v2.pdf") == "contract v2"

    def test_normalize_separators(self):
        assert _normalize_filename("acme-corp_msa(2024).pdf") == "acme corp msa 2024"

    def test_lowercase(self):
        assert _normalize_filename("ACME_MSA.pdf") == "acme msa"


class TestStringSimilarity:
    def test_identical(self):
        assert _string_similarity("hello world", "hello world") == 1.0

    def test_no_overlap(self):
        assert _string_similarity("foo bar", "baz qux") == 0.0

    def test_partial_overlap(self):
        sim = _string_similarity("acme corp msa", "acme corp sow")
        assert 0.3 < sim < 0.8

    def test_empty_strings(self):
        assert _string_similarity("", "") == 0.0
        assert _string_similarity("hello", "") == 0.0


class TestTitleGeneration:
    def test_with_type_and_parties(self):
        title = _generate_title("contract.pdf", "Acme Corp", "Beta LLC", "MSA")
        assert "MSA" in title
        assert "Acme Corp" in title

    def test_filename_fallback(self):
        title = _generate_title("my_contract_draft.pdf", "", "", "other")
        assert title == "My Contract"

    def test_type_only(self):
        title = _generate_title("file.pdf", "", "", "SOW")
        assert title == "Untitled SOW"

    def test_page_filename_not_used_as_title(self):
        title = _generate_title("page_1_of_7.pdf", "Acme Corp", "Beta LLC", "NDA")
        assert title == "Acme Corp - Beta LLC NDA"
