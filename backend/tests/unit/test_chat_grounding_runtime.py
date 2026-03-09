"""Runtime tests for grounded-chat enforcement behaviors."""

import pytest

from app.services import chat as chat_service


class _DeterministicLLM:
    def complete(self, prompt: str, max_tokens: int = 2048) -> str:
        return "Payment terms are Net 30 days. [Doc: hallucinated.pdf, Page: 99]"


@pytest.mark.asyncio
async def test_chat_returns_not_found_when_retrieval_is_low(monkeypatch):
    async def _low_conf_search(**kwargs):
        return [
            {
                "chunk_id": "chunk-1",
                "document_id": "doc-1",
                "contract_id": "contract-1",
                "content": "Unrelated text.",
                "page_number": 1,
                "document_title": "contract.pdf",
                "score": 0.11,
            }
        ]

    monkeypatch.setattr(chat_service, "hybrid_search", _low_conf_search)
    monkeypatch.setattr(chat_service, "get_llm_provider_runtime", lambda: (_DeterministicLLM(), "mock", "mock-v1"))

    result = await chat_service.chat_with_contracts(
        db=None,
        tenant_id="tenant-1",
        message="What are termination fees?",
    )

    assert result["answer"].startswith("Not found in documents")
    assert result["model_used"] == "retrieval-only"


@pytest.mark.asyncio
async def test_chat_enforces_verified_citations(monkeypatch):
    async def _strong_search(**kwargs):
        return [
            {
                "chunk_id": "chunk-1",
                "document_id": "doc-1",
                "contract_id": "contract-1",
                "content": "Payment terms are Net 30 days from invoice.",
                "page_number": 4,
                "document_title": "MSA.pdf",
                "score": 0.92,
            }
        ]

    monkeypatch.setattr(chat_service, "hybrid_search", _strong_search)
    monkeypatch.setattr(chat_service, "get_llm_provider_runtime", lambda: (_DeterministicLLM(), "mock", "mock-v1"))

    result = await chat_service.chat_with_contracts(
        db=None,
        tenant_id="tenant-1",
        message="What are payment terms?",
    )

    assert "Sources:" in result["answer"]
    assert "[Doc: MSA.pdf, Page: 4]" in result["answer"]
    assert "hallucinated.pdf" not in result["answer"]
    assert result["citations"][0]["document_title"] == "MSA.pdf"
