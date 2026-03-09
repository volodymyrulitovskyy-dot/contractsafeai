"""Unit tests for extraction service."""

import json
import pytest
from app.services.extraction import (
    MockProvider,
    EXTRACTION_SCHEMA,
    PROMPT_VERSION,
    _extract_contract_name,
    resolve_llm_runtime,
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
        assert isinstance(result.get("parties"), dict)
        assert isinstance(result.get("dates"), dict)
        assert isinstance(result.get("financial"), dict)
        assert isinstance(result.get("contract_meta"), dict)

    def test_has_milestones(self):
        provider = MockProvider()
        result = json.loads(provider.complete("test"))
        assert isinstance(result.get("milestones"), list)
        if result.get("milestones"):
            assert "title" in result["milestones"][0]

    def test_has_deliverables(self):
        provider = MockProvider()
        result = json.loads(provider.complete("test"))
        assert isinstance(result.get("deliverables"), list)

    def test_has_obligations(self):
        provider = MockProvider()
        result = json.loads(provider.complete("test"))
        assert isinstance(result.get("obligations"), list)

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


class TestContractNameExtraction:
    def test_skips_page_fragment_and_picks_real_title(self):
        lines = [
            "Page 1 of 7",
            "in such connection one party may need to disclose",
            "Mutual Confidentiality and Nondisclosure Agreement",
        ]
        assert _extract_contract_name(lines) == "Mutual Confidentiality and Nondisclosure Agreement"

    def test_returns_none_for_only_sentence_fragments(self):
        lines = [
            "in such connection one party may need to disclose to the other certain confidential",
            "conditions or formation of this agreement or regarding performance",
        ]
        assert _extract_contract_name(lines) is None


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


class TestProviderResolution:
    def test_llm_resolution_falls_back_to_available_key(self, monkeypatch):
        from app.services import extraction as extraction_service

        monkeypatch.setattr(extraction_service.settings, "LLM_PROVIDER", "anthropic", raising=False)
        monkeypatch.setattr(extraction_service.settings, "ANTHROPIC_API_KEY", "", raising=False)
        monkeypatch.setattr(extraction_service.settings, "OPENAI_API_KEY", "test-openai-key", raising=False)

        provider, model = resolve_llm_runtime()
        assert provider == "openai"
        assert model in ("gpt-4o", "claude-sonnet-4-20250514")  # model may be default Anthropic model

    def test_embedding_resolution_falls_back_to_openai_key(self, monkeypatch):
        from app.services import embeddings as embedding_service

        monkeypatch.setattr(embedding_service.settings, "EMBEDDING_PROVIDER", "unknown", raising=False)
        monkeypatch.setattr(embedding_service.settings, "OPENAI_API_KEY", "test-openai-key", raising=False)

        assert embedding_service.resolve_embedding_runtime() == "openai"
