"""RAG chatbot service with citations."""

import re
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.search import hybrid_search
from app.services.extraction import get_llm_provider_runtime

CHAT_SYSTEM_PROMPT = """You are a contract analysis assistant for contract.AI. You help users understand their contracts by answering questions based on the retrieved document context.

CRITICAL RULES:
1. ONLY answer based on the provided document context below. Do NOT use knowledge outside these documents.
2. For every claim you make, cite the source using [Doc: document_title, Page: N] format.
3. If the information is NOT found in the provided context, say: "I could not find this information in the available documents. You may want to check [suggest where to look]."
4. NEVER invent or hallucinate citations. If you're unsure, say so.
5. Be precise and concise. Use bullet points for multiple items.
6. When discussing financial terms, be exact with numbers and dates.

DOCUMENT CONTEXT:
{context}

CONVERSATION HISTORY:
{history}
"""

MIN_RETRIEVAL_SCORE = 0.1
MIN_CONFIDENT_RETRIEVAL = 0.35
CITATION_PATTERN = re.compile(r"\[Doc:[^\]]+\]")


def _not_found_answer(citations: list[dict]) -> str:
    if not citations:
        return (
            "Not found in documents. I could not find this information in the available documents. "
            "You may want to check if the relevant contract pages were uploaded and processed."
        )

    source_labels = []
    for citation in citations[:3]:
        title = citation.get("document_title") or "Unknown Document"
        page = citation.get("page_number") or "?"
        source_labels.append(f"{title} (page {page})")

    suggestions = ", ".join(source_labels)
    return (
        "Not found in documents. I could not find high-confidence evidence for this question in the available "
        f"chunks. You may want to review: {suggestions}."
    )


def _attach_verified_citations(answer: str, citations: list[dict]) -> str:
    sanitized = CITATION_PATTERN.sub("", answer or "").strip()
    if not citations:
        return sanitized

    lines = [sanitized, "", "Sources:"]
    for citation in citations[:5]:
        title = citation.get("document_title") or "Unknown Document"
        page = citation.get("page_number") if citation.get("page_number") is not None else "?"
        lines.append(f"- [Doc: {title}, Page: {page}]")
    return "\n".join(lines).strip()


async def chat_with_contracts(
    db: AsyncSession,
    tenant_id: str,
    message: str,
    contract_id: Optional[str] = None,
    visible_contract_ids: set[str] | list[str] | None = None,
    conversation_history: list[dict] = None,
) -> dict:
    """
    RAG chat: retrieve relevant chunks, compose answer with citations.
    """
    # Step 1: Retrieve relevant chunks
    search_results = await hybrid_search(
        db=db,
        tenant_id=tenant_id,
        query=message,
        search_type="hybrid",
        limit=10,
        visible_contract_ids=visible_contract_ids,
    )

    # Filter by contract if specified
    if contract_id:
        search_results = [r for r in search_results if r.get("contract_id") == contract_id]

    # Filter by minimum score
    search_results = [r for r in search_results if r.get("score", 0) >= MIN_RETRIEVAL_SCORE]

    # Calculate retrieval confidence
    if search_results:
        top_hits = search_results[:5]
        retrieval_confidence = min(
            sum(r.get("score", 0) for r in top_hits) / max(len(top_hits), 1),
            1.0,
        )
    else:
        retrieval_confidence = 0.0

    # Step 2: Build context from retrieved chunks
    context_parts = []
    citations = []
    seen_docs = set()

    for i, result in enumerate(search_results[:8]):
        doc_title = result.get("document_title", "Unknown Document")
        page = result.get("page_number", "?")
        content = result.get("content", "")

        context_parts.append(
            f"[Source {i+1}] Document: {doc_title}, Page: {page}\n{content}"
        )

        doc_key = f"{result.get('document_id')}_{page}"
        if doc_key not in seen_docs:
            seen_docs.add(doc_key)
            citations.append({
                "document_id": result.get("document_id", ""),
                "document_title": doc_title,
                "page_number": page if isinstance(page, int) else None,
                "snippet": content[:200] + "..." if len(content) > 200 else content,
                "confidence": result.get("score", 0),
            })

    context = "\n\n---\n\n".join(context_parts) if context_parts else "No relevant documents found."

    if not search_results or retrieval_confidence < MIN_CONFIDENT_RETRIEVAL:
        return {
            "answer": _not_found_answer(citations),
            "citations": citations[:3] if search_results else [],
            "retrieval_confidence": retrieval_confidence,
            "model_used": "retrieval-only",
        }

    # Step 3: Build conversation history
    history_text = ""
    if conversation_history:
        for msg in conversation_history[-6:]:  # Last 6 messages for context
            role = msg.get("role", "user")
            content = msg.get("content", "")
            history_text += f"{role.upper()}: {content}\n"

    # Step 4: Generate answer using LLM
    llm, _, model_name = get_llm_provider_runtime()

    full_prompt = CHAT_SYSTEM_PROMPT.format(
        context=context,
        history=history_text,
    ) + f"\n\nUSER QUESTION: {message}\n\nASSISTANT:"

    try:
        raw_answer = llm.complete(full_prompt, max_tokens=2048)
        answer = _attach_verified_citations(raw_answer, citations)
    except Exception as e:
        answer = f"I encountered an error while processing your question. Please try again. Error: {str(e)}"

    return {
        "answer": answer,
        "citations": citations,
        "retrieval_confidence": retrieval_confidence,
        "model_used": model_name,
    }
