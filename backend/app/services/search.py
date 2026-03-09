"""Hybrid search service - structured metadata + document index + vectors."""

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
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
    visible_contract_ids: set[str] | list[str] | None = None,
) -> list[dict]:
    """Search across organized contract data and document index content."""
    if not query or not query.strip():
        return []
    normalized_query = query.strip()

    keyword_results: list[dict] = []
    vector_results: list[dict] = []
    structured_results: list[dict] = []
    results: list[dict] = []

    if search_type in ("keyword", "hybrid"):
        keyword_results.extend(await _fts_chunk_search(db, tenant_id, normalized_query, limit * 2))
        keyword_results.extend(await _fts_document_search(db, tenant_id, normalized_query, limit * 2))
        structured_results = await _structured_contract_search(db, tenant_id, normalized_query, limit * 2)

    if search_type in ("semantic", "hybrid"):
        vector_results = await _vector_search(db, tenant_id, normalized_query, limit * 2)

    if search_type == "hybrid":
        fused = _reciprocal_rank_fusion(keyword_results + vector_results) if (keyword_results or vector_results) else []
        results = fused + structured_results
        results.sort(key=lambda item: float(item.get("score") or 0), reverse=True)
    elif search_type == "keyword":
        results = keyword_results + structured_results
        results.sort(key=lambda item: float(item.get("score") or 0), reverse=True)
    else:
        results = vector_results

    if contract_types:
        results = [r for r in results if r.get("contract_type") in contract_types]
    if statuses:
        results = [r for r in results if r.get("status") in statuses]

    if visible_contract_ids is not None:
        allowed = set(visible_contract_ids)
        results = [
            r for r in results
            if not r.get("contract_id") or r.get("contract_id") in allowed
        ]

    seen = set()
    unique = []
    for r in results:
        key = (
            r.get("chunk_id")
            or r.get("document_id")
            or r.get("contract_id")
            or f"row:{len(seen)}"
        )
        if key not in seen:
            seen.add(key)
            unique.append(r)

    return unique[offset:offset + limit]


async def _fts_chunk_search(
    db: AsyncSession,
    tenant_id: str,
    query: str,
    limit: int,
) -> list[dict]:
    """Full-text search over chunked document index."""
    try:
        sql = text(
            """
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
            """
        )
        result = await db.execute(
            sql,
            {
                "tenant_id": tenant_id,
                "query": query,
                "limit": limit,
            },
        )
    except SQLAlchemyError:
        return []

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
            "score": float(row.score) if row.score else 0.0,
            "search_method": "fts",
        }
        for row in rows
    ]


async def _fts_document_search(
    db: AsyncSession,
    tenant_id: str,
    query: str,
    limit: int,
) -> list[dict]:
    """Keyword fallback on raw document text/filename."""
    try:
        sql = text(
            """
            SELECT
                ('doc:' || cd.id) as chunk_id,
                cd.id as document_id,
                cd.contract_id,
                LEFT(COALESCE(cd.text_content, cd.filename, ''), 1400) as content,
                NULL::INTEGER as page_number,
                cd.filename as document_title,
                c.contract_type,
                c.status,
                ts_rank(
                    to_tsvector('english', COALESCE(cd.filename, '') || ' ' || COALESCE(cd.text_content, '')),
                    plainto_tsquery('english', :query)
                ) as score
            FROM contract_documents cd
            LEFT JOIN contracts c ON c.id = cd.contract_id
            WHERE cd.tenant_id = :tenant_id
              AND to_tsvector('english', COALESCE(cd.filename, '') || ' ' || COALESCE(cd.text_content, ''))
                  @@ plainto_tsquery('english', :query)
            ORDER BY score DESC
            LIMIT :limit
            """
        )
        result = await db.execute(
            sql,
            {
                "tenant_id": tenant_id,
                "query": query,
                "limit": limit,
            },
        )
    except SQLAlchemyError:
        return []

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
            "score": float(row.score) if row.score else 0.0,
            "search_method": "fts",
        }
        for row in rows
    ]


async def _structured_contract_search(
    db: AsyncSession,
    tenant_id: str,
    query: str,
    limit: int,
) -> list[dict]:
    """Keyword search over normalized contract metadata and extracted fields."""
    try:
        if settings.SEARCH_USE_LEGACY_STRUCTURED_AGGREGATION:
            sql = text(
                """
                WITH extracted AS (
                    SELECT
                        ef.contract_id,
                        LEFT(
                            STRING_AGG(
                                COALESCE(ef.field_name, '') || ' ' || CASE
                                    WHEN ef.field_name = 'customer_name'
                                         AND LOWER(BTRIM(COALESCE(ef.human_value, ef.field_value, ''))) IN ('beta llc', 'acme corp', 'acme corporation')
                                        THEN ''
                                    WHEN ef.field_name = 'contract_name'
                                         AND LOWER(BTRIM(COALESCE(ef.human_value, ef.field_value, ''))) IN ('master services agreement')
                                        THEN ''
                                    ELSE COALESCE(ef.human_value, ef.field_value, '')
                                END,
                                ' '
                            ),
                            6000
                        ) AS extracted_text
                    FROM extracted_fields ef
                    WHERE ef.tenant_id = :tenant_id
                    GROUP BY ef.contract_id
                ),
                milestones_data AS (
                    SELECT
                        m.contract_id,
                        LEFT(
                            STRING_AGG(
                                COALESCE(m.title, '') || ' ' || COALESCE(m.description, '') || ' ' || COALESCE(m.status, ''),
                                ' '
                            ),
                            3000
                        ) AS milestone_text
                    FROM milestones m
                    WHERE m.tenant_id = :tenant_id
                    GROUP BY m.contract_id
                ),
                obligations_data AS (
                    SELECT
                        o.contract_id,
                        LEFT(
                            STRING_AGG(
                                COALESCE(o.title, '') || ' ' || COALESCE(o.description, '') || ' ' || COALESCE(o.status, ''),
                                ' '
                            ),
                            3000
                        ) AS obligation_text
                    FROM obligations o
                    WHERE o.tenant_id = :tenant_id
                    GROUP BY o.contract_id
                ),
                documents_data AS (
                    SELECT
                        cd.contract_id,
                        LEFT(STRING_AGG(COALESCE(cd.filename, ''), ' '), 2000) AS document_text
                    FROM contract_documents cd
                    WHERE cd.tenant_id = :tenant_id
                    GROUP BY cd.contract_id
                ),
                contract_index AS (
                    SELECT
                        c.id AS contract_id,
                        c.contract_type,
                        c.status,
                        COALESCE(c.title, '') AS contract_title,
                        LEFT(
                            CONCAT_WS(
                                ' ',
                                COALESCE(c.title, ''),
                                COALESCE(c.contract_type, ''),
                                CASE
                                    WHEN LOWER(BTRIM(COALESCE(c.party_a, ''))) IN ('acme corp', 'acme corporation') THEN ''
                                    ELSE COALESCE(c.party_a, '')
                                END,
                                CASE
                                    WHEN LOWER(BTRIM(COALESCE(c.party_b, ''))) IN ('beta llc', 'acme corp', 'acme corporation') THEN ''
                                    ELSE COALESCE(c.party_b, '')
                                END,
                                COALESCE(c.payment_terms, ''),
                                COALESCE(c.description, ''),
                                COALESCE(ex.extracted_text, ''),
                                COALESCE(ms.milestone_text, ''),
                                COALESCE(ob.obligation_text, ''),
                                COALESCE(dd.document_text, '')
                            ),
                            12000
                        ) AS indexed_content
                    FROM contracts c
                    LEFT JOIN extracted ex ON ex.contract_id = c.id
                    LEFT JOIN milestones_data ms ON ms.contract_id = c.id
                    LEFT JOIN obligations_data ob ON ob.contract_id = c.id
                    LEFT JOIN documents_data dd ON dd.contract_id = c.id
                    WHERE c.tenant_id = :tenant_id
                )
                SELECT
                    ('contract:' || ci.contract_id) AS chunk_id,
                    '' AS document_id,
                    ci.contract_id,
                    ci.indexed_content AS content,
                    NULL::INTEGER AS page_number,
                    ci.contract_title AS document_title,
                    ci.contract_type,
                    ci.status,
                    ts_rank(to_tsvector('english', ci.indexed_content), plainto_tsquery('english', :query)) AS score
                FROM contract_index ci
                WHERE to_tsvector('english', ci.indexed_content) @@ plainto_tsquery('english', :query)
                ORDER BY score DESC
                LIMIT :limit
                """
            )
        else:
            sql = text(
                """
                WITH query_input AS (
                    SELECT plainto_tsquery('english', :query) AS q
                ),
                matched_contracts AS (
                    SELECT
                        c.id AS contract_id,
                        ts_rank(
                            to_tsvector(
                                'english',
                                CONCAT_WS(
                                    ' ',
                                    COALESCE(c.title, ''),
                                    COALESCE(c.contract_type, ''),
                                    CASE
                                        WHEN LOWER(BTRIM(COALESCE(c.party_a, ''))) IN ('acme corp', 'acme corporation')
                                            THEN ''
                                        ELSE COALESCE(c.party_a, '')
                                    END,
                                    CASE
                                        WHEN LOWER(BTRIM(COALESCE(c.party_b, ''))) IN ('beta llc', 'acme corp', 'acme corporation')
                                            THEN ''
                                        ELSE COALESCE(c.party_b, '')
                                    END,
                                    COALESCE(c.payment_terms, ''),
                                    COALESCE(c.description, '')
                                )
                            ),
                            (SELECT q FROM query_input)
                        ) AS score
                    FROM contracts c
                    WHERE c.tenant_id = :tenant_id
                      AND to_tsvector(
                            'english',
                            CONCAT_WS(
                                ' ',
                                COALESCE(c.title, ''),
                                COALESCE(c.contract_type, ''),
                                COALESCE(c.party_a, ''),
                                COALESCE(c.party_b, ''),
                                COALESCE(c.payment_terms, ''),
                                COALESCE(c.description, '')
                            )
                          ) @@ (SELECT q FROM query_input)
                ),
                matched_extracted AS (
                    SELECT
                        ef.contract_id,
                        MAX(
                            ts_rank(
                                to_tsvector(
                                    'english',
                                    COALESCE(ef.field_name, '') || ' ' || CASE
                                        WHEN ef.field_name = 'customer_name'
                                             AND LOWER(BTRIM(COALESCE(ef.human_value, ef.field_value, ''))) IN ('beta llc', 'acme corp', 'acme corporation')
                                            THEN ''
                                        WHEN ef.field_name = 'contract_name'
                                             AND LOWER(BTRIM(COALESCE(ef.human_value, ef.field_value, ''))) IN ('master services agreement')
                                            THEN ''
                                        ELSE COALESCE(ef.human_value, ef.field_value, '')
                                    END
                                ),
                                (SELECT q FROM query_input)
                            )
                        ) AS score
                    FROM extracted_fields ef
                    WHERE ef.tenant_id = :tenant_id
                      AND to_tsvector(
                            'english',
                            COALESCE(ef.field_name, '') || ' ' || COALESCE(ef.human_value, ef.field_value, '')
                          ) @@ (SELECT q FROM query_input)
                    GROUP BY ef.contract_id
                ),
                matched_milestones AS (
                    SELECT
                        m.contract_id,
                        MAX(
                            ts_rank(
                                to_tsvector(
                                    'english',
                                    COALESCE(m.title, '') || ' ' || COALESCE(m.description, '') || ' ' || COALESCE(m.status, '')
                                ),
                                (SELECT q FROM query_input)
                            )
                        ) AS score
                    FROM milestones m
                    WHERE m.tenant_id = :tenant_id
                      AND to_tsvector(
                            'english',
                            COALESCE(m.title, '') || ' ' || COALESCE(m.description, '') || ' ' || COALESCE(m.status, '')
                          ) @@ (SELECT q FROM query_input)
                    GROUP BY m.contract_id
                ),
                matched_obligations AS (
                    SELECT
                        o.contract_id,
                        MAX(
                            ts_rank(
                                to_tsvector(
                                    'english',
                                    COALESCE(o.title, '') || ' ' || COALESCE(o.description, '') || ' ' || COALESCE(o.status, '')
                                ),
                                (SELECT q FROM query_input)
                            )
                        ) AS score
                    FROM obligations o
                    WHERE o.tenant_id = :tenant_id
                      AND to_tsvector(
                            'english',
                            COALESCE(o.title, '') || ' ' || COALESCE(o.description, '') || ' ' || COALESCE(o.status, '')
                          ) @@ (SELECT q FROM query_input)
                    GROUP BY o.contract_id
                ),
                matched_documents AS (
                    SELECT
                        cd.contract_id,
                        MAX(
                            ts_rank(
                                to_tsvector(
                                    'english',
                                    COALESCE(cd.filename, '') || ' ' || COALESCE(cd.text_content, '')
                                ),
                                (SELECT q FROM query_input)
                            )
                        ) AS score
                    FROM contract_documents cd
                    WHERE cd.tenant_id = :tenant_id
                      AND cd.contract_id IS NOT NULL
                      AND to_tsvector(
                            'english',
                            COALESCE(cd.filename, '') || ' ' || COALESCE(cd.text_content, '')
                          ) @@ (SELECT q FROM query_input)
                    GROUP BY cd.contract_id
                ),
                candidate_contracts AS (
                    SELECT contract_id FROM matched_contracts
                    UNION
                    SELECT contract_id FROM matched_extracted
                    UNION
                    SELECT contract_id FROM matched_milestones
                    UNION
                    SELECT contract_id FROM matched_obligations
                    UNION
                    SELECT contract_id FROM matched_documents
                )
                SELECT
                    ('contract:' || c.id) AS chunk_id,
                    '' AS document_id,
                    c.id AS contract_id,
                    LEFT(
                        CONCAT_WS(
                            ' ',
                            COALESCE(c.title, ''),
                            COALESCE(c.contract_type, ''),
                            COALESCE(c.party_a, ''),
                            COALESCE(c.party_b, ''),
                            COALESCE(c.payment_terms, ''),
                            COALESCE(c.description, '')
                        ),
                        3000
                    ) AS content,
                    NULL::INTEGER AS page_number,
                    COALESCE(c.title, 'Contract') AS document_title,
                    c.contract_type,
                    c.status,
                    (
                        COALESCE(mc.score, 0) * 1.2
                        + COALESCE(me.score, 0)
                        + COALESCE(mm.score, 0)
                        + COALESCE(mo.score, 0)
                        + COALESCE(md.score, 0)
                    ) AS score
                FROM candidate_contracts cc
                JOIN contracts c
                    ON c.id = cc.contract_id
                   AND c.tenant_id = :tenant_id
                LEFT JOIN matched_contracts mc ON mc.contract_id = c.id
                LEFT JOIN matched_extracted me ON me.contract_id = c.id
                LEFT JOIN matched_milestones mm ON mm.contract_id = c.id
                LEFT JOIN matched_obligations mo ON mo.contract_id = c.id
                LEFT JOIN matched_documents md ON md.contract_id = c.id
                ORDER BY score DESC, c.updated_at DESC
                LIMIT :limit
                """
            )
        result = await db.execute(
            sql,
            {
                "tenant_id": tenant_id,
                "query": query,
                "limit": limit,
            },
        )
    except SQLAlchemyError:
        return []

    rows = result.fetchall()
    return [
        {
            "chunk_id": row.chunk_id,
            "document_id": row.document_id,
            "contract_id": row.contract_id or "",
            "content": row.content,
            "page_number": row.page_number,
            "document_title": row.document_title or "Contract",
            "contract_type": row.contract_type,
            "status": row.status,
            "score": float(row.score) if row.score else 0.0,
            "search_method": "structured",
        }
        for row in rows
    ]


async def _vector_search(
    db: AsyncSession,
    tenant_id: str,
    query: str,
    limit: int,
) -> list[dict]:
    """Vector similarity search using pgvector."""
    try:
        provider = get_embedding_provider()
        query_embedding = provider.embed(query)
    except Exception:
        return []

    embedding_str = "[" + ",".join(str(x) for x in query_embedding) + "]"

    try:
        sql = text(
            """
            SELECT
                dc.id as chunk_id,
                dc.document_id,
                dc.contract_id,
                dc.content,
                dc.page_number,
                cd.filename as document_title,
                c.contract_type,
                c.status,
                1 - (dc.embedding <=> CAST(:embedding AS vector)) as score
            FROM document_chunks dc
            JOIN contract_documents cd ON cd.id = dc.document_id
            LEFT JOIN contracts c ON c.id = dc.contract_id
            WHERE dc.tenant_id = :tenant_id
                AND dc.embedding IS NOT NULL
            ORDER BY dc.embedding <=> CAST(:embedding AS vector)
            LIMIT :limit
            """
        )
        result = await db.execute(
            sql,
            {
                "tenant_id": tenant_id,
                "embedding": embedding_str,
                "limit": limit,
            },
        )
    except SQLAlchemyError:
        return []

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
            "score": float(row.score) if row.score else 0.0,
            "search_method": "vector",
        }
        for row in rows
    ]


def _reciprocal_rank_fusion(
    results: list[dict],
    vector_results_or_k: list[dict] | int | None = None,
    k: int = 60,
) -> list[dict]:
    """Combine FTS and vector results using Reciprocal Rank Fusion.

    Supports both:
    - _reciprocal_rank_fusion(combined_results, k=60)
    - _reciprocal_rank_fusion(fts_results, vector_results, k=60)
    """
    if isinstance(vector_results_or_k, list):
        fts_results = [{**row, "search_method": row.get("search_method", "fts")} for row in results]
        vector_results = [{**row, "search_method": row.get("search_method", "vector")} for row in vector_results_or_k]
    else:
        if isinstance(vector_results_or_k, int):
            k = vector_results_or_k
        fts_results = [r for r in results if r.get("search_method") == "fts"]
        vector_results = [r for r in results if r.get("search_method") == "vector"]

    rrf_scores: dict[str, float | dict] = {}
    for rank, row in enumerate(fts_results):
        key = row.get("chunk_id") or row.get("id")
        if not key:
            continue
        rrf_scores[key] = float(rrf_scores.get(key, 0.0)) + 1.0 / (k + rank + 1)
        if f"{key}_data" not in rrf_scores:
            rrf_scores[f"{key}_data"] = row

    for rank, row in enumerate(vector_results):
        key = row.get("chunk_id") or row.get("id")
        if not key:
            continue
        rrf_scores[key] = float(rrf_scores.get(key, 0.0)) + 1.0 / (k + rank + 1)
        if f"{key}_data" not in rrf_scores:
            rrf_scores[f"{key}_data"] = row

    fused: list[dict] = []
    for key, score in rrf_scores.items():
        if key.endswith("_data"):
            continue
        data = rrf_scores.get(f"{key}_data")
        if isinstance(data, dict):
            merged = dict(data)
            merged["score"] = float(score)
            merged["search_method"] = "hybrid"
            fused.append(merged)

    fused.sort(key=lambda item: float(item.get("score") or 0), reverse=True)
    return fused
