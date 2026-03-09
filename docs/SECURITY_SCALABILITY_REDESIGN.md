# contract.AI Security + Scalability Redesign (2026-02-22)

## 1) Current-State Review

### Strengths
- Multi-tenant isolation with `tenant_id` across core tables.
- Strong password policy and account lockout controls.
- Audit logging for critical actions.
- Async ingestion pipeline with Redis queue and worker separation.
- Search stack supports FTS + vector retrieval.

### Gaps Found
- Security headers were not fully enforced on all API responses.
- Request throttling was mostly path/IP based, with weak endpoint sensitivity.
- Request body guardrails were not globally enforced.
- CORS/method/header policy was broad for production hardening.
- Search structured query used heavy runtime aggregation, which degrades at higher scale.
- Several high-value indexes for tenant-scale filtering/queue/search were missing.


## 2) Target Architecture (Strict Security + High Scale)

```text
                    +-----------------------------+
                    |    CloudFront / CDN + WAF  |
                    +--------------+--------------+
                                   |
                             TLS 1.3 only
                                   |
                    +--------------v--------------+
                    |   API Edge (ALB / Gateway) |
                    |  - Header normalization     |
                    |  - Request size controls    |
                    |  - JWT authn pre-check      |
                    +--------------+--------------+
                                   |
                    +--------------v--------------+
                    |      FastAPI App Tier       |
                    |  - Tenant-aware RBAC/ACL    |
                    |  - Audit events             |
                    |  - Rate-limit policy tiers  |
                    |  - Security headers         |
                    +--------------+--------------+
                                   |
              +--------------------+--------------------+
              |                    |                    |
    +---------v--------+  +--------v--------+  +--------v--------+
    | RDS Postgres+    |  | Redis (HA)      |  | Object Storage  |
    | pgvector         |  | - Queue          |  | S3 (SSE-KMS)    |
    | - OLTP + FTS     |  | - Rate limits    |  | + immutable logs|
    +---------+--------+  +--------+--------+  +--------+--------+
              |                    |                    |
              |          +---------v---------+          |
              |          | Worker Fleet      |          |
              |          | - OCR/extraction  |          |
              |          | - Matching/index  |          |
              |          | - Retry/DLQ       |          |
              |          +---------+---------+          |
              |                    |                    |
              +--------------------+--------------------+
                                   |
                         +---------v---------+
                         | Search API Layer  |
                         | (hybrid retrieval)|
                         +-------------------+
```


## 3) Strict Security Baseline

### Identity + Access
- OIDC/Auth0 for workforce login; local auth only for controlled fallback.
- RBAC + contract-level ACL checks in every read/write path.
- Account lockout with Redis-backed counters.
- Mandatory strong password policy.
- Tenant-bound user identity verification on every request.

### API + Transport
- HTTPS-only option (`HTTPS_ONLY`) with HSTS support.
- Security headers on all API responses:
  - `X-Content-Type-Options`
  - `X-Frame-Options`
  - `Referrer-Policy`
  - `Permissions-Policy`
  - `Content-Security-Policy` (API-safe baseline)
- `Cache-Control: no-store` for auth endpoints.
- Request body size hard limit (`MAX_REQUEST_BODY_BYTES`).
- Endpoint-aware throttling:
  - auth
  - upload/sync
  - write
  - read

### Data + Secrets
- Production guardrails in config:
  - reject short JWT secrets
  - reject insecure placeholder secrets
  - reject wildcard CORS unless explicitly allowed
  - require security headers in production
- Runtime creation of critical performance/security indexes in Postgres.
- Redis keys for lockout counters use hashed email fingerprints.


## 4) Scalability Design for 1000s Customers + 1000s Contracts

### Data Plane
- Add tenant-first composite indexes for list/filter/sort hot paths:
  - contracts (`tenant_id`, `status`, `updated_at`, `created_at`, `expiration_date`)
  - documents (`tenant_id`, `processing_status`, `created_at`, `contract_id`)
  - extraction/review queue tables
  - obligations/milestones scheduling tables
- Enable FTS expression indexes:
  - `document_chunks.content`
  - `contract_documents.filename + text_content`
- Enable pgvector ANN index (HNSW, fallback IVFFlat).

### Query Plane
- Replace expensive structured search aggregation with candidate-based scoring.
- Keep legacy mode behind flag: `SEARCH_USE_LEGACY_STRUCTURED_AGGREGATION`.
- Use explicit page-size bounds and tenant scoping on all list APIs.

### Ingestion Plane
- Queue-first ingestion mode by default for throughput; inline mode only when required.
- Worker fleet scale-out by queue depth:
  - ingestion
  - extraction
  - indexing
  - source sync
- Retry + dead-letter routing for failed/poison jobs (next phase).

### Capacity Practices
- Tune pool sizes via env:
  - async and sync DB pool controls now configurable.
- Add SLO metrics and autoscaling triggers (next phase):
  - queue lag
  - p95 API latency
  - DB CPU + connections
  - extraction throughput


## 5) Changes Implemented in This Redesign

### Security hardening implemented
- Endpoint-aware rate limiting policy.
- Request payload global size limit.
- Security headers middleware.
- Auth cache-control hardening.
- Production security guardrails in config validation.
- Tenant consistency validation in auth middleware.
- Reduced sensitive Redis key exposure in login lockout keys.

### Scalability upgrades implemented
- Runtime index bootstrap for high-volume read/write/search paths.
- Additional model-level indexes for tenancy-heavy access patterns.
- Structured search query redesigned to reduce full-scan aggregation pressure.
- DB pooling settings made configurable by environment.


## 6) Next-Phase Design (Recommended)

1. Move auth tokens from browser `localStorage` to HttpOnly secure cookies with rotation and revocation.
2. Add centralized SIEM pipeline (audit logs + auth events + ingestion failures).
3. Add per-tenant KMS envelope encryption for highly sensitive extracted fields.
4. Add dedicated search projection table/materialized view for structured search and near-real-time refresh workers.
5. Add queue dead-letter channels and replay tooling.
6. Add canary + blue/green deployment with automatic rollback gates.

