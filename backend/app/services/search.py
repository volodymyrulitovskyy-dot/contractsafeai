"""Hybrid search service - FTS + pgvector."""

from typing import Optional
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.services.embeddings import get_embedding_provider

settings = get_settings()


async def hybrid_search(
    db: AsyncSession,
    tenant_id: str,
    query: str,
    search_type: str = "hybrid",
    contract_types: list[str] = None,
    statuses: list[str] = None,
    limit: int = 20,
    offset: int = 0,
) -> list[dict]:
    """
    Perform hybrid search combining FTS and vector similarity.
    Uses Reciprocal Rank Fusion (RRF) to combine scores.
    """
    results = []

    if search_type in ("keyword", "hybrid"):
        fts_results = await _fts_search(db, tenant_id, query, limit * 2)
        results.extend(fts_results)

    if search_type in ("semantic", "hybrid"):
        vector_results = await _vector_search(db, tenant_id, query, limit * 2)
        results.extend(vector_results)

    if search_type == "hybrid" and results:
        results = _reciprocal_rank_fusion(results)

    # Apply filters
    if contract_types:
        results = [r for r in results if r.get("contract_type") in contract_types]
    if statuses:
        results = [r for r in results if r.get("status") in statuses]

    # Deduplicate by chunk_id
    seen = set()
    unique = []
    for r in results:
        key = r.get("chunk_id", r.get("document_id", ""))
        if key not in seen:
            seen.add(key)
            unique.append(r)

    return unique[offset:offset + limit]


async def _fts_search(
    db: AsyncSession, tenant_id: str, query: str, limit: int
) -> list[dict]:
    """Full-text search using Postgres tsvector."""
    sql = text("""
        SELECT
            dc.id as chunk_id,
            dc.document_id,
            dc.contract_id,
            dc.content,
            dc.page_number,
            cd.filename as document_title,
            c.contract_type,
            c.status,
            ts_rank(to_tsvector('english', dc.content), plainto_tsquery('english', :query)) as score
        FROM document_chunks dc
        JOIN contract_documents cd ON cd.id = dc.document_id
        LEFT JOIN contracts c ON c.id = dc.contract_id
        WHERE dc.tenant_id = :tenant_id
            AND to_tsvector('english', dc.content) @@ plainto_tsquery('english', :query)
        ORDER BY score DESC
        LIMIT :limit
    """)

    result = await db.execute(sql, {
        "tenant_id": tenant_id,
        "query": query,
        "limit": limit,
    })

    rows = result.fetchall()
    return [
        {
            "chunk_id": row.chunk_id,
            "document_id": row.document_id,
            "contract_id": row.contract_id or "",
            "content": row.content,
            "page_number": row.page_number,
            "document_title": row.document_title,
            "contract_type": row.contract_type,
            "status": row.status,
            "score": float(row.score),
            "search_method": "fts",
        }
        for row in rows
    ]


async def _vector_search(
    db: AsyncSession, tenant_id: str, query: str, limit: int
) -> list[dict]:
    """Vector similarity search using pgvector."""
    try:
        provider = get_embedding_provider()
        query_embedding = provider.embed(query)
    except Exception:
        return []  # Embeddings not available

    # Format embedding for pgvector
    embedding_str = "[" + ",".join(str(x) for x in query_embedding) + "]"

    sql = text("""
        SELECT
            dc.id as chunk_id,
            dc.document_id,
            dc.contract_id,
            dc.content,
            dc.page_number,
            cd.filename as document_title,
            c.contract_type,
            c.status,
            1 - (dc.embedding <=> :embedding::vector) as score
        FROM document_chunks dc
        JOIN contract_documents cd ON cd.id = dc.document_id
        LEFT JOIN contracts c ON c.id = dc.contract_id
        WHERE dc.tenant_id = :tenant_id
            AND dc.embedding IS NOT NULL
        ORDER BY dc.embedding <=> :embedding::vector
        LIMIT :limit
    """)

    result = await db.execute(sql, {
        "tenant_id": tenant_id,
        "embedding": embedding_str,
        "limit": limit,
    })

    rows = result.fetchall()
    return [
        {
            "chunk_id": row.chunk_id,
            "document_id": row.document_id,
            "contract_id": row.contract_id or "",
            "content": row.content,
            "page_number": row.page_number,
            "document_title": row.document_title,
            "contract_type": row.contract_type,
            "status": row.status,
            "score": float(row.score) if row.score else 0,
            "search_method": "vector",
        }
        for row in rows
    ]


def _reciprocal_rank_fusion(results: list[dict], k: int = 60) -> list[dict]:
    """Combine FTS and vector results using RRF."""
    # Group by search method
    fts_results = [r for r in results if r.get("search_method") == "fts"]
    vector_results = [r for r in results if r.get("search_method") == "vector"]

    # Compute RRF scores
    rrf_scores = {}
    for rank, r in enumerate(fts_results):
        key = r["chunk_id"]
        rrf_scores[key] = rrf_scores.get(key, 0) + 1.0 / (k + rank + 1)
        if key not in rrf_scores or not isinstance(rrf_scores.get(key + "_data"), dict):
            rrf_scores[key + "_data"] = r

    for rank, r in enumerate(vector_results):
        key = r["chunk_id"]
        rrf_scores[key] = rrf_scores.get(key, 0) + 1.0 / (k + rank + 1)
        if key + "_data" not in rrf_scores:
            rrf_scores[key + "_data"] = r

    # Sort by combined score
    scored = []
    for key, score in rrf_scores.items():
        if key.endswith("_data"):
            continue
        data = rrf_scores.get(key + "_data", {})
        if data:
            data["score"] = score
            data["search_method"] = "hybrid"
            scored.append(data)

    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored
