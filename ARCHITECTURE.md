# ContractSaveAI — Architecture & Decisions

## Executive Summary

ContractSaveAI is a multi-tenant SaaS contract management and AI intelligence
platform. It combines a robust contract repository with AI-powered extraction,
classification, matching, hybrid search, and a citations-grounded chatbot.

## Assumptions & Decisions

| # | Decision | Rationale |
|---|----------|-----------|
| 1 | **Next.js 14 App Router + Tailwind** frontend | Modern React SSR, excellent DX |
| 2 | **FastAPI + SQLAlchemy 2.0** backend | Async, type-safe, OpenAPI auto-gen |
| 3 | **Postgres 16 + pgvector** | Single DB for relational + vector; swap to OpenSearch later via interface |
| 4 | **Redis + RQ** workers | Simpler than Celery for MVP; same Redis used for caching/rate-limiting |
| 5 | **MinIO** locally, S3 in prod | S3-compatible; zero code change |
| 6 | **JWT + bcrypt** auth | Stateless sessions; MFA-ready design via TOTP column |
| 7 | **tenant_id on every row** | Row-level multi-tenancy; RLS policies + app-layer checks |
| 8 | **Anthropic Claude** as default LLM | Provider-abstracted via interface; swap to OpenAI/local |
| 9 | **OpenAI-compatible embeddings** | Default text-embedding-3-small; provider-abstracted |
| 10 | **PyMuPDF + Tesseract OCR** | Fast PDF text extraction with OCR fallback |
| 11 | **Append-only audit_log table** | SOC 2 audit trail; no UPDATE/DELETE allowed |
| 12 | **RBAC: owner / admin / member / viewer** | Per-tenant roles; contract-level ACLs for future |
| 13 | **Idempotency via SHA-256 hash + tenant + filename** | Prevents duplicate uploads |
| 14 | **Structured JSON extraction with retry** | LLM outputs JSON Schema; validate + retry + fallback |
| 15 | **Hybrid search: FTS + pgvector cosine** | Reciprocal rank fusion for combined results |

## Architecture Diagram (ASCII)

```
┌─────────────────────────────────────────────────────────────────────┐
│                        BROWSER (Next.js SPA)                        │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌────────┐ ┌────────────┐ │
│  │  Login/  │ │ Contract │ │  Review  │ │ Search │ │  Chat UI   │ │
│  │  Signup  │ │ List+Det │ │  Queue   │ │        │ │ (Citations)│ │
│  └──────────┘ └──────────┘ └──────────┘ └────────┘ └────────────┘ │
└────────────────────────────┬────────────────────────────────────────┘
                             │ HTTPS (JWT Bearer)
                             ▼
┌─────────────────────────────────────────────────────────────────────┐
│                     API GATEWAY (FastAPI)                            │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌────────┐ ┌────────────┐ │
│  │  Auth    │ │Contracts │ │Documents │ │ Search │ │   Chat     │ │
│  │  RBAC    │ │  CRUD    │ │  Upload  │ │  API   │ │   RAG      │ │
│  │  Audit   │ │          │ │  Bulk    │ │        │ │            │ │
│  └──────────┘ └──────────┘ └──────────┘ └────────┘ └────────────┘ │
│  ┌──────────────────────────────────────────────────────────────┐   │
│  │  Middleware: TenantContext, RateLimit, RequestID, AuditLog   │   │
│  └──────────────────────────────────────────────────────────────┘   │
└──────────┬──────────┬───────────┬───────────┬───────────────────────┘
           │          │           │           │
     ┌─────▼──┐  ┌───▼────┐ ┌───▼────┐ ┌───▼─────┐
     │Postgres│  │ Redis  │ │ MinIO  │ │  LLM    │
     │pgvector│  │Queue+  │ │  (S3)  │ │Provider │
     │  FTS   │  │Cache   │ │        │ │Anthropic│
     └────────┘  └───┬────┘ └────────┘ └─────────┘
                     │
              ┌──────▼──────────────────────────────┐
              │          RQ WORKERS                   │
              │  ┌───────────┐  ┌─────────────────┐  │
              │  │ Ingestion │  │   AI Extraction  │  │
              │  │ Pipeline  │  │   Pipeline       │  │
              │  │           │  │                  │  │
              │  │• Malware  │  │• Classification  │  │
              │  │  Scan     │  │• Field Extract   │  │
              │  │• Validate │  │• Milestone Det.  │  │
              │  │• Extract  │  │• Obligation Det. │  │
              │  │  Text/OCR │  │• Risk Flags      │  │
              │  │• Chunk    │  │• Provenance      │  │
              │  │• Embed    │  │                  │  │
              │  │• Index    │  │                  │  │
              │  └───────────┘  └─────────────────┘  │
              │  ┌───────────┐  ┌─────────────────┐  │
              │  │ Matching  │  │   Indexing       │  │
              │  │ & Dedup   │  │   (FTS+Vector)   │  │
              │  └───────────┘  └─────────────────┘  │
              └──────────────────────────────────────┘
```

## Event Flow

```
Upload ──► DocumentUploaded
             │
             ▼
         TextExtracted
             │
             ▼
       DocumentClassified
             │
             ▼
        ContractMatched
             │
             ▼
      ExtractionCompleted
             │
             ▼
         IndexUpdated
             │
         (if low confidence)
             ▼
        ReviewRequired
```

## Security Controls Matrix

| Control | Implementation | SOC 2 | ISO 27001 |
|---------|---------------|-------|-----------|
| Authentication | JWT + bcrypt + session expiry | CC6.1 | A.9.4.2 |
| Authorization | RBAC + tenant isolation | CC6.3 | A.9.2.3 |
| Audit Logging | Append-only table, all mutations | CC7.2 | A.12.4.1 |
| Encryption in Transit | TLS 1.3 (nginx/ALB) | CC6.7 | A.10.1.1 |
| Encryption at Rest | S3 SSE + Postgres TDE notes | CC6.7 | A.10.1.1 |
| Input Validation | Pydantic schemas + file type checks | CC6.6 | A.14.1.2 |
| Rate Limiting | Redis sliding window | CC6.1 | A.14.1.2 |
| Secrets Management | Env vars + .env.example | CC6.1 | A.10.1.2 |
| Backup/Restore | Postgres pg_dump hooks | CC7.5 | A.12.3.1 |
| Vulnerability Mgmt | SAST + dep scan CI hooks | CC7.1 | A.12.6.1 |
