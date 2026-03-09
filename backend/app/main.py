"""FastAPI application entry point."""

import uuid
import time
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

import app.models  # noqa: F401  # Ensure all SQLAlchemy models are registered.
from app.core.config import get_settings
from app.core.database import async_engine, Base
from app.api.v1.router import api_router
from app.middleware.rate_limit import rate_limit_check
from app.services.embeddings import get_embedding_runtime_info
from app.services.extraction import get_llm_runtime_info
from app.utils.logging import setup_logging

settings = get_settings()
logger = structlog.get_logger()
CRITICAL_SCHEMA_TABLES = (
    "contract_access_assignments",
    "contract_approval_workflows",
    "contract_approval_steps",
    "contract_approval_comments",
    "approval_workflow_templates",
    "extraction_profiles",
)
DOCS_PATHS = {"/docs", "/redoc", "/openapi.json"}
AUTH_PATH_PREFIX = "/api/v1/auth"


def _create_critical_tables_only(sync_conn):
    """Create only critical tables needed by newer runtime features."""
    tables = [Base.metadata.tables[name] for name in CRITICAL_SCHEMA_TABLES if name in Base.metadata.tables]
    if tables:
        Base.metadata.create_all(bind=sync_conn, tables=tables)


async def _create_runtime_indexes(conn) -> None:
    """Create high-value indexes for tenant-scale workloads (idempotent)."""
    if not settings.DATABASE_AUTO_CREATE_RUNTIME_INDEXES:
        return
    if async_engine.url.get_backend_name() != "postgresql":
        return

    ddl_statements = [
        # Contract list/filter/sort performance at tenant scale.
        "CREATE INDEX IF NOT EXISTS ix_contracts_tenant_created_at ON contracts (tenant_id, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS ix_contracts_tenant_updated_at ON contracts (tenant_id, updated_at DESC)",
        "CREATE INDEX IF NOT EXISTS ix_contracts_tenant_expiration_date ON contracts (tenant_id, expiration_date)",
        "CREATE INDEX IF NOT EXISTS ix_contracts_tenant_status_updated ON contracts (tenant_id, status, updated_at DESC)",
        # Document ingestion/status queue views.
        "CREATE INDEX IF NOT EXISTS ix_docs_tenant_status_created ON contract_documents (tenant_id, processing_status, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS ix_docs_tenant_contract_created ON contract_documents (tenant_id, contract_id, created_at DESC)",
        # Extraction/review queue lookups.
        "CREATE INDEX IF NOT EXISTS ix_extraction_runs_tenant_status_created ON extraction_runs (tenant_id, status, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS ix_extraction_runs_tenant_contract_created ON extraction_runs (tenant_id, contract_id, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS ix_extracted_fields_tenant_review_queue ON extracted_fields (tenant_id, needs_review, human_verified, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS ix_extracted_fields_tenant_contract_field ON extracted_fields (tenant_id, contract_id, field_name)",
        "CREATE INDEX IF NOT EXISTS ix_review_tasks_tenant_status_priority_created ON review_tasks (tenant_id, status, priority, created_at DESC)",
        # Calendar/schedule workloads.
        "CREATE INDEX IF NOT EXISTS ix_obligations_tenant_due_status ON obligations (tenant_id, due_date, status)",
        "CREATE INDEX IF NOT EXISTS ix_milestones_tenant_due_status ON milestones (tenant_id, due_date, status)",
        # FTS expression indexes for large text search.
        "CREATE INDEX IF NOT EXISTS ix_chunks_fts_gin ON document_chunks USING GIN (to_tsvector('english', content))",
        "CREATE INDEX IF NOT EXISTS ix_documents_fts_gin ON contract_documents USING GIN (to_tsvector('english', COALESCE(filename, '') || ' ' || COALESCE(text_content, '')))",
    ]
    for ddl in ddl_statements:
        try:
            await conn.execute(text(ddl))
        except SQLAlchemyError as exc:
            logger.warning("Runtime index creation skipped", ddl=ddl, error=str(exc))

    # Try HNSW first; fallback to IVFFlat if not available in current pgvector/runtime.
    vector_index_ddl = """
    DO $$
    BEGIN
        IF to_regclass('public.document_chunks') IS NOT NULL THEN
            BEGIN
                CREATE INDEX IF NOT EXISTS ix_chunks_embedding_hnsw
                ON document_chunks
                USING hnsw (embedding vector_cosine_ops);
            EXCEPTION WHEN others THEN
                BEGIN
                    CREATE INDEX IF NOT EXISTS ix_chunks_embedding_ivfflat
                    ON document_chunks
                    USING ivfflat (embedding vector_cosine_ops)
                    WITH (lists = 100);
                EXCEPTION WHEN others THEN
                    NULL;
                END;
            END;
        END IF;
    END $$;
    """
    try:
        await conn.execute(text(vector_index_ddl))
    except SQLAlchemyError as exc:
        logger.warning("Vector index creation skipped", error=str(exc))


def _should_apply_hsts(request: Request) -> bool:
    forwarded_proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    if forwarded_proto == "https":
        return True
    return request.url.scheme == "https"


def _apply_security_headers(response: Response, request: Request) -> None:
    if not settings.SECURITY_HEADERS_ENABLED:
        return

    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = settings.X_FRAME_OPTIONS
    response.headers["Referrer-Policy"] = settings.REFERRER_POLICY
    response.headers["Permissions-Policy"] = settings.PERMISSIONS_POLICY

    if request.url.path not in DOCS_PATHS:
        response.headers["Content-Security-Policy"] = settings.CONTENT_SECURITY_POLICY

    if _should_apply_hsts(request):
        hsts = f"max-age={settings.HSTS_MAX_AGE_SECONDS}"
        if settings.HSTS_INCLUDE_SUBDOMAINS:
            hsts += "; includeSubDomains"
        if settings.HSTS_PRELOAD:
            hsts += "; preload"
        response.headers["Strict-Transport-Security"] = hsts

    if request.url.path.startswith(AUTH_PATH_PREFIX):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown events."""
    setup_logging()
    logger.info("Starting contract.AI", version=settings.APP_VERSION)

    # Full bootstrap can be disabled for serverless cold starts, but critical
    # feature tables are still verified so runtime flows don't fail.
    if settings.DATABASE_INIT_ON_STARTUP:
        async with async_engine.begin() as conn:
            if async_engine.url.get_backend_name() == "postgresql":
                # Required for pgvector-backed embeddings on Postgres/Supabase.
                await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            await conn.run_sync(Base.metadata.create_all)
            await _create_runtime_indexes(conn)

            # Enforce append-only audit logs at the database layer.
            if async_engine.url.get_backend_name() == "postgresql":
                await conn.execute(
                    text(
                        """
                        CREATE OR REPLACE FUNCTION prevent_audit_log_mutation()
                        RETURNS TRIGGER AS $$
                        BEGIN
                            RAISE EXCEPTION 'audit_logs is append-only';
                        END;
                        $$ LANGUAGE plpgsql;
                        """
                    )
                )
                await conn.execute(
                    text(
                        """
                        DO $$
                        BEGIN
                            IF NOT EXISTS (
                                SELECT 1 FROM pg_trigger WHERE tgname = 'audit_logs_no_update'
                            ) THEN
                                CREATE TRIGGER audit_logs_no_update
                                BEFORE UPDATE ON audit_logs
                                FOR EACH ROW EXECUTE FUNCTION prevent_audit_log_mutation();
                            END IF;
                        END
                        $$;
                        """
                    )
                )
                await conn.execute(
                    text(
                        """
                        DO $$
                        BEGIN
                            IF NOT EXISTS (
                                SELECT 1 FROM pg_trigger WHERE tgname = 'audit_logs_no_delete'
                            ) THEN
                                CREATE TRIGGER audit_logs_no_delete
                                BEFORE DELETE ON audit_logs
                                FOR EACH ROW EXECUTE FUNCTION prevent_audit_log_mutation();
                            END IF;
                        END
                        $$;
                        """
                    )
                )
        logger.info("Database tables created/verified")
    else:
        async with async_engine.begin() as conn:
            if async_engine.url.get_backend_name() == "postgresql":
                await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            await conn.run_sync(_create_critical_tables_only)
            await _create_runtime_indexes(conn)
        logger.info("Critical database tables verified")
    yield
    logger.info("Shutting down contract.AI")


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="Multi-tenant Contract Intelligence Platform",
    lifespan=lifespan,
    docs_url="/docs" if settings.ENVIRONMENT != "production" else None,
    redoc_url="/redoc" if settings.ENVIRONMENT != "production" else None,
)

# CORS
cors_origins = [origin.strip() for origin in settings.CORS_ORIGINS.split(",") if origin.strip()]
allow_all_origins = len(cors_origins) == 1 and cors_origins[0] == "*"
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if allow_all_origins else cors_origins,
    allow_credentials=not allow_all_origins,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Requested-With", "X-Request-ID"],
    expose_headers=["X-Request-ID", "X-Response-Time"],
)


# Request ID + timing middleware
@app.middleware("http")
async def add_request_context(request: Request, call_next):
    request_id = str(uuid.uuid4())
    start_time = time.time()
    request.state.request_id = request_id

    if settings.HTTPS_ONLY and not _should_apply_hsts(request):
        response = JSONResponse(
            status_code=400,
            content={"detail": "HTTPS is required"},
            headers={"X-Request-ID": request_id},
        )
        _apply_security_headers(response, request)
        return response

    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > settings.MAX_REQUEST_BODY_BYTES:
                response = JSONResponse(
                    status_code=413,
                    content={"detail": "Request payload is too large"},
                    headers={"X-Request-ID": request_id},
                )
                _apply_security_headers(response, request)
                return response
        except ValueError:
            pass

    try:
        await rate_limit_check(request)
    except HTTPException as exc:
        duration = time.time() - start_time
        response = JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
        origin = request.headers.get("origin")
        if origin:
            if allow_all_origins:
                response.headers["Access-Control-Allow-Origin"] = "*"
            elif origin in cors_origins:
                response.headers["Access-Control-Allow-Origin"] = origin
                response.headers["Vary"] = "Origin"
                response.headers["Access-Control-Allow-Credentials"] = "true"
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Response-Time"] = f"{duration:.3f}s"
        _apply_security_headers(response, request)
        return response

    response: Response = await call_next(request)

    duration = time.time() - start_time
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Response-Time"] = f"{duration:.3f}s"
    _apply_security_headers(response, request)

    logger.info(
        "request",
        method=request.method,
        path=request.url.path,
        status=response.status_code,
        duration=f"{duration:.3f}",
        request_id=request_id,
    )

    return response


# Include API routes
app.include_router(api_router)


# Health check
@app.get("/health")
async def health_check():
    llm_runtime = get_llm_runtime_info()
    embedding_runtime = get_embedding_runtime_info()
    return {
        "status": "healthy",
        "version": settings.APP_VERSION,
        "service": settings.APP_NAME,
        "ai": {
            "llm_provider": llm_runtime["provider"],
            "llm_model": llm_runtime["model"],
            "embedding_provider": embedding_runtime["provider"],
            "using_mock": llm_runtime["using_mock"] or embedding_runtime["using_mock"],
        },
    }


# Basic metrics endpoint
@app.get("/metrics")
async def metrics():
    """Basic metrics endpoint - extend with Prometheus in production."""
    llm_runtime = get_llm_runtime_info()
    embedding_runtime = get_embedding_runtime_info()
    return {
        "service": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "status": "running",
        "ai": {
            "llm_provider": llm_runtime["provider"],
            "embedding_provider": embedding_runtime["provider"],
            "using_mock": llm_runtime["using_mock"] or embedding_runtime["using_mock"],
        },
    }
