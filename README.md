# ContractSaveAI

AI-Powered Multi-Tenant Contract Intelligence Platform

## Quick Start (Local Development)

### Prerequisites
- Docker & Docker Compose
- Git

### 1. Clone and Configure
```bash
cd ContractSaveAI
cp .env.example .env
# Edit .env with your API keys (optional - mock providers work without keys)
```

### 2. Start All Services
```bash
docker compose up --build
```

This starts:
| Service    | URL                      | Purpose                    |
|------------|--------------------------|----------------------------|
| Frontend   | http://localhost:3000     | Next.js UI                 |
| Backend    | http://localhost:8000     | FastAPI API                |
| API Docs   | http://localhost:8000/docs| Swagger/OpenAPI            |
| Postgres   | localhost:5432           | Database + pgvector        |
| Redis      | localhost:6379           | Queue + Cache              |
| MinIO      | http://localhost:9001     | Object Storage Console     |
| Worker     | (background)             | RQ ingestion pipeline      |

### 3. Create Account
1. Open http://localhost:3000
2. Click "Sign up"
3. Create account (password: min 12 chars, uppercase, lowercase, digit, special char)
4. You're in!

### Optional: Enable Google Login via Auth0
1. In `.env`, set:
   - `AUTH_MODE=hybrid` (or `auth0`)
   - `AUTH0_DOMAIN`, `AUTH0_CLIENT_ID` (and optional `AUTH0_AUDIENCE`)
   - `NEXT_PUBLIC_AUTH_MODE=hybrid` (or `auth0`)
   - `NEXT_PUBLIC_AUTH0_DOMAIN`, `NEXT_PUBLIC_AUTH0_CLIENT_ID` (and optional `NEXT_PUBLIC_AUTH0_AUDIENCE`)
2. Restart `docker compose up --build`.
3. Google sign-in appears on `/login` and `/signup`.

### 4. Upload Contracts
1. Go to Contracts page
2. Drag & drop PDF files (up to 100 at once)
3. Watch processing status update in real-time
4. AI extracts: parties, dates, terms, milestones, deliverables, obligations

### 5. Search & Chat
- **Search**: Hybrid keyword + semantic search across all contracts
- **Chat**: Ask questions with citation-grounded answers

## Architecture

```
Browser ──► Next.js ──► FastAPI ──► Postgres (pgvector)
                           │
                           ├──► Redis (RQ Queue)
                           │        │
                           │        └──► Workers (Ingestion + Extraction)
                           │
                           ├──► MinIO (S3 Object Storage)
                           │
                           └──► LLM Provider (Anthropic/OpenAI/Mock)
```

## API Endpoints

| Method | Path                              | Description              |
|--------|-----------------------------------|--------------------------|
| POST   | /api/v1/auth/signup               | Create tenant + user     |
| POST   | /api/v1/auth/login                | Authenticate             |
| GET    | /api/v1/auth/me                   | Current user profile     |
| GET    | /api/v1/contracts                 | List contracts (paginated)|
| POST   | /api/v1/contracts                 | Create contract          |
| GET    | /api/v1/contracts/{id}            | Get contract detail      |
| PATCH  | /api/v1/contracts/{id}            | Update contract          |
| GET    | /api/v1/contracts/{id}/fields     | Get extracted fields     |
| PATCH  | /api/v1/contracts/{id}/fields/{fid}| Override extracted field |
| POST   | /api/v1/documents/upload          | Bulk upload PDFs         |
| GET    | /api/v1/documents/status          | Processing status        |
| POST   | /api/v1/documents/sync            | Start Google Drive/Desktop sync |
| GET    | /api/v1/documents/sync/{job_id}   | Source sync job status   |
| POST   | /api/v1/search                    | Hybrid search            |
| POST   | /api/v1/chat                      | RAG chatbot              |
| GET    | /api/v1/reviews                   | List review tasks        |
| GET    | /api/v1/reviews/counts            | Review counts by type    |
| PATCH  | /api/v1/reviews/{id}              | Resolve review           |
| POST   | /api/v1/reviews/bulk-approve      | Bulk approve reviews     |
| GET    | /health                           | Health check             |
| GET    | /metrics                          | Basic metrics            |

## Development

### Backend (without Docker)
```bash
cd backend
python -m venv venv
source venv/bin/activate  # or venv\Scripts\activate on Windows
pip install -r requirements.txt
uvicorn app.main:app --reload
```

### Frontend (without Docker)
```bash
cd frontend
npm install
npm run dev
```

### Run Tests
```bash
cd backend
pytest tests/unit -v
pytest tests/integration -v
```

## Cloud Deployment

See `docs/DEPLOYMENT.md` for GitHub + Supabase + Vercel deployment steps.
Pipeline event contracts are documented in `docs/EVENT_SCHEMAS.md`.

## Security & Scalability Redesign

Strict-security architecture and high-scale redesign details are documented in:

- `docs/SECURITY_SCALABILITY_REDESIGN.md`

## Security Controls

- JWT authentication with bcrypt password hashing
- Strong password policy (12+ chars, complexity requirements)
- RBAC: owner / admin / member / viewer
- Multi-tenant isolation (tenant_id on every table)
- Append-only audit logging
- Rate limiting (Redis sliding window)
- File type validation (magic bytes, not just extension)
- Input validation via Pydantic schemas
- Request ID tracking for observability
- CORS configuration

## AI Pipeline

1. **Upload** → file validation + malware scan stub
2. **Text Extraction** → PyMuPDF + Tesseract OCR fallback
3. **Classification** → keyword heuristics + LLM
4. **Matching** → filename + party name similarity → attach to contract
5. **Chunking** → per-page + semantic splitting
6. **Embedding** → OpenAI text-embedding-3-small (or mock)
7. **Extraction** → structured JSON via LLM with retry + validation
8. **Indexing** → FTS + pgvector for hybrid search
9. **Review** → low confidence items → human review queue

## Environment Variables

See `.env.example` for all configuration options.

## License

Proprietary - All rights reserved.
