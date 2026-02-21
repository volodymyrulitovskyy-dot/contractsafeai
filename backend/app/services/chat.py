"""RAG chatbot service with citations."""

import json
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.services.search import hybrid_search
from app.services.extraction import get_llm_provider

settings = get_settings()

CHAT_SYSTEM_PROMPT = """You are a contract analysis assistant for ContractSaveAI. You help users understand their contracts by answering questions based on the retrieved document context.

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


async def chat_with_contracts(
    db: AsyncSession,
    tenant_id: str,
    message: str,
    contract_id: Optional[str] = None,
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
    )

    # Filter by contract if specified
    if contract_id:
        search_results = [r for r in search_results if r.get("contract_id") == contract_id]

    # Filter by minimum score
    search_results = [r for r in search_results if r.get("score", 0) >= MIN_RETRIEVAL_SCORE]

    # Calculate retrieval confidence
    if search_results:
        retrieval_confidence = min(
            sum(r.get("score", 0) for r in search_results[:5]) / 5,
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

    # Step 3: Build conversation history
    history_text = ""
    if conversation_history:
        for msg in conversation_history[-6:]:  # Last 6 messages for context
            role = msg.get("role", "user")
            content = msg.get("content", "")
            history_text += f"{role.upper()}: {content}\n"

    # Step 4: Generate answer using LLM
    llm = get_llm_provider()
    model_name = settings.LLM_MODEL if settings.LLM_PROVIDER != "mock" else "mock-v1"

    full_prompt = CHAT_SYSTEM_PROMPT.format(
        context=context,
        history=history_text,
    ) + f"\n\nUSER QUESTION: {message}\n\nASSISTANT:"

    try:
        answer = llm.complete(full_prompt, max_tokens=2048)
    except Exception as e:
        answer = f"I encountered an error while processing your question. Please try again. Error: {str(e)}"

    # Step 5: Handle low confidence
    if retrieval_confidence < 0.2 and search_results:
        answer = (
            "I found some potentially relevant content but my confidence is low. "
            "Here's what I found:\n\n" + answer +
            "\n\n*Note: This answer may be incomplete. Consider checking the original documents directly.*"
        )
    elif not search_results:
        answer = (
            "I could not find any relevant information in the available documents "
            "to answer your question. Please try:\n"
            "- Rephrasing your question\n"
            "- Checking if the relevant documents have been uploaded\n"
            "- Searching for specific terms in the search page"
        )
        citations = []

    return {
        "answer": answer,
        "citations": citations,
        "retrieval_confidence": retrieval_confidence,
        "model_used": model_name,
    }
