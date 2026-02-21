"""Unit tests for extraction service."""

import json
import pytest
from app.services.extraction import (
    MockProvider,
    EXTRACTION_SCHEMA,
    PROMPT_VERSION,
)


class TestMockProvider:
    def test_returns_valid_json(self):
        provider = MockProvider()
        result = provider.complete("test prompt")
        parsed = json.loads(result)
        assert "parties" in parsed
        assert "dates" in parsed
        assert "financial" in parsed

    def test_has_required_fields(self):
        provider = MockProvider()
        result = json.loads(provider.complete("test"))
        assert "party_a" in result["parties"]
        assert "party_b" in result["parties"]
        assert "effective_date" in result["dates"]
        assert "total_value" in result["financial"]

    def test_has_milestones(self):
        provider = MockProvider()
        result = json.loads(provider.complete("test"))
        assert len(result.get("milestones", [])) > 0
        assert "title" in result["milestones"][0]

    def test_has_deliverables(self):
        provider = MockProvider()
        result = json.loads(provider.complete("test"))
        assert len(result.get("deliverables", [])) > 0

    def test_has_obligations(self):
        provider = MockProvider()
        result = json.loads(provider.complete("test"))
        assert len(result.get("obligations", [])) > 0

    def test_has_confidence_scores(self):
        provider = MockProvider()
        result = json.loads(provider.complete("test"))
        scores = result.get("confidence_scores", {})
        assert "overall" in scores
        assert 0 <= scores["overall"] <= 1


class TestExtractionSchema:
    def test_schema_structure(self):
        assert EXTRACTION_SCHEMA["type"] == "object"
        props = EXTRACTION_SCHEMA["properties"]
        assert "parties" in props
        assert "dates" in props
        assert "financial" in props
        assert "milestones" in props
        assert "deliverables" in props
        assert "obligations" in props
        assert "key_clauses" in props
        assert "risk_flags" in props
        assert "confidence_scores" in props

    def test_prompt_version(self):
        assert PROMPT_VERSION.startswith("v")


class TestEmbeddings:
    def test_mock_embedding_deterministic(self):
        from app.services.embeddings import MockEmbeddingProvider

        provider = MockEmbeddingProvider()
        emb1 = provider.embed("test text")
        emb2 = provider.embed("test text")
        assert emb1 == emb2

    def test_mock_embedding_dimensions(self):
        from app.services.embeddings import MockEmbeddingProvider

        provider = MockEmbeddingProvider()
        emb = provider.embed("test text")
        assert len(emb) == 1536  # Default dimensions

    def test_mock_embedding_different_text(self):
        from app.services.embeddings import MockEmbeddingProvider

        provider = MockEmbeddingProvider()
        emb1 = provider.embed("text one")
        emb2 = provider.embed("text two")
        assert emb1 != emb2

    def test_mock_embedding_unit_vector(self):
        from app.services.embeddings import MockEmbeddingProvider

        provider = MockEmbeddingProvider()
        emb = provider.embed("test text")
        magnitude = sum(v ** 2 for v in emb) ** 0.5
        assert abs(magnitude - 1.0) < 0.01
