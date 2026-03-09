"""Search and chat endpoints."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.placeholder_data import is_placeholder_contract_name
from app.middleware.auth import get_current_user, CurrentUser
from app.schemas.search import (
    SearchRequest, SearchResponse, SearchResult,
    ChatRequest, ChatResponse, Citation,
)
from app.services.search import hybrid_search
from app.services.chat import chat_with_contracts
from app.services.contract_access import (
    assert_contract_access_or_404,
    get_visible_contract_ids_for_user,
)

router = APIRouter(tags=["search"])


@router.post("/search", response_model=SearchResponse)
async def search_contracts(
    request: SearchRequest,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Hybrid search across contracts and documents."""
    visible_contract_ids = await get_visible_contract_ids_for_user(db, current_user)
    results = await hybrid_search(
        db=db,
        tenant_id=current_user.tenant_id,
        query=request.query,
        search_type=request.search_type,
        contract_types=request.contract_types or None,
        statuses=request.statuses or None,
        limit=request.page_size,
        offset=(request.page - 1) * request.page_size,
        visible_contract_ids=visible_contract_ids,
    )

    search_results = [
        SearchResult(
            contract_id=r.get("contract_id", ""),
            document_id=r.get("document_id", ""),
            title=(
                "Untitled Contract"
                if is_placeholder_contract_name(r.get("document_title", ""))
                else r.get("document_title", "")
            ),
            contract_type=r.get("contract_type"),
            snippet=r.get("content", "")[:300],
            page_number=r.get("page_number"),
            score=r.get("score", 0),
        )
        for r in results
    ]

    return SearchResponse(
        results=search_results,
        total=len(search_results),
        query=request.query,
        search_type=request.search_type,
    )


@router.post("/chat", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """RAG-powered contract Q&A with citations."""
    if request.contract_id:
        await assert_contract_access_or_404(db, current_user, request.contract_id)
    visible_contract_ids = await get_visible_contract_ids_for_user(db, current_user)
    result = await chat_with_contracts(
        db=db,
        tenant_id=current_user.tenant_id,
        message=request.message,
        contract_id=request.contract_id,
        visible_contract_ids=visible_contract_ids,
        conversation_history=[
            {"role": m.role, "content": m.content}
            for m in request.conversation_history
        ],
    )

    return ChatResponse(
        answer=result["answer"],
        citations=[
            Citation(
                document_id=c["document_id"],
                document_title=c["document_title"],
                page_number=c.get("page_number"),
                snippet=c["snippet"],
                confidence=c.get("confidence", 0),
            )
            for c in result["citations"]
        ],
        retrieval_confidence=result["retrieval_confidence"],
        model_used=result["model_used"],
    )
