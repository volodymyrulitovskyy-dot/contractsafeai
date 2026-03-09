# Deploy ContractSaveAI (GitHub + Supabase + Vercel)

This guide deploys:
- `frontend` to Vercel (Next.js UI)
- `backend` to Vercel (FastAPI)
- database + storage to Supabase
- source to GitHub

## 1. Push to GitHub

Create a new empty GitHub repo, then run from the project root:

```powershell
git add .
git commit -m "Initial ContractSaveAI portal with cloud deployment config"
git branch -M main
git remote add origin https://github.com/<YOUR_USER>/<YOUR_REPO>.git
git push -u origin main
```

## 2. Configure Supabase

1. Create a Supabase project.
2. In SQL Editor, run:

```sql
create extension if not exists vector;
```

3. In Storage, create a private bucket named `contracts`.
4. In Storage S3 settings, create S3 access keys.
5. Copy connection info:
- Pooler host (`<POOLER_HOST>`)
- Project ref (`<PROJECT_REF>`)
- Database password

## 3. Deploy Backend to Vercel

Backend is preconfigured for Vercel with:
- `backend/api/index.py`
- `backend/vercel.json`

### Set backend env vars

Use `backend/.env.vercel.example` as the template.

Important values:
- `DATABASE_URL` and `DATABASE_URL_SYNC`: Supabase Postgres URLs
- `S3_ENDPOINT_URL`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_BUCKET_NAME`: Supabase Storage S3 config
- `INGESTION_MODE=inline` for serverless processing
- `SOURCE_SYNC_MODE=inline` for small/medium source sync jobs on Vercel
- `CORS_ORIGINS=https://<frontend-domain>`
- `JWT_SECRET_KEY` (strong random secret)
- `GOOGLE_SERVICE_ACCOUNT_JSON` for Google Drive folder sync
- `ENVIRONMENT=production`
- `HTTPS_ONLY=true`
- `SECURITY_HEADERS_ENABLED=true`
- `AUTH_COOKIE_SECURE=true`
- `AUTH_COOKIE_SAMESITE=none`
- `AUTH_COOKIE_NAME=contract_ai_session`
- `AUTH_COOKIE_MAX_AGE_SECONDS=3600`

For high-volume sync (1000+ docs), use `SOURCE_SYNC_MODE=queue` and run an external worker process that listens to Redis.

### Deploy

```powershell
npx vercel@latest login
npx vercel@latest link --cwd backend
npx vercel@latest env add DATABASE_URL production --cwd backend
npx vercel@latest env add DATABASE_URL_SYNC production --cwd backend
npx vercel@latest env add REDIS_URL production --cwd backend
npx vercel@latest env add INGESTION_MODE production --cwd backend
npx vercel@latest env add SOURCE_SYNC_MODE production --cwd backend
npx vercel@latest env add SOURCE_SYNC_MAX_FILES production --cwd backend
npx vercel@latest env add SOURCE_SYNC_JOB_TTL_SECONDS production --cwd backend
npx vercel@latest env add SOURCE_SYNC_JOB_TIMEOUT_SECONDS production --cwd backend
npx vercel@latest env add S3_ENDPOINT_URL production --cwd backend
npx vercel@latest env add S3_ACCESS_KEY production --cwd backend
npx vercel@latest env add S3_SECRET_KEY production --cwd backend
npx vercel@latest env add S3_BUCKET_NAME production --cwd backend
npx vercel@latest env add JWT_SECRET_KEY production --cwd backend
npx vercel@latest env add CORS_ORIGINS production --cwd backend
npx vercel@latest env add GOOGLE_SERVICE_ACCOUNT_JSON production --cwd backend
npx vercel@latest env add LLM_PROVIDER production --cwd backend
npx vercel@latest env add EMBEDDING_PROVIDER production --cwd backend
npx vercel@latest env add OPENAI_API_KEY production --cwd backend
npx vercel@latest env add LLM_MODEL production --cwd backend
npx vercel@latest env add EMBEDDING_MODEL production --cwd backend
npx vercel@latest deploy --cwd backend --prod
```

Save the backend URL, e.g. `https://contractsaveai-api.vercel.app`.

## 4. Deploy Frontend to Vercel

Use `frontend/.env.vercel.example` as template.

Set:
- `NEXT_PUBLIC_API_URL=https://<BACKEND_URL>`
- `NEXT_PUBLIC_AUTH_MODE=auth0`
- `NEXT_PUBLIC_AUTH0_DOMAIN=<YOUR_AUTH0_DOMAIN>`
- `NEXT_PUBLIC_AUTH0_CLIENT_ID=<YOUR_AUTH0_CLIENT_ID>`
- `NEXT_PUBLIC_AUTH0_AUDIENCE=<YOUR_AUTH0_API_AUDIENCE>` (optional)
- `NEXT_PUBLIC_AUTH0_CONNECTION=google-oauth2`

Deploy:

```powershell
npx vercel@latest login
npx vercel@latest link --cwd frontend
npx vercel@latest env add NEXT_PUBLIC_API_URL production --cwd frontend
npx vercel@latest env add NEXT_PUBLIC_AUTH_MODE production --cwd frontend
npx vercel@latest env add NEXT_PUBLIC_AUTH0_DOMAIN production --cwd frontend
npx vercel@latest env add NEXT_PUBLIC_AUTH0_CLIENT_ID production --cwd frontend
npx vercel@latest env add NEXT_PUBLIC_AUTH0_AUDIENCE production --cwd frontend
npx vercel@latest env add NEXT_PUBLIC_AUTH0_CONNECTION production --cwd frontend
npx vercel@latest deploy --cwd frontend --prod
```

## 5. Configure Auth0 + Google

1. In Auth0, create a Regular Web Application (or SPA) and enable Google social connection.
2. Allowed callback URLs:
   - `https://<FRONTEND_URL>/auth/callback`
3. Allowed logout URLs:
   - `https://<FRONTEND_URL>`
4. Allowed web origins:
   - `https://<FRONTEND_URL>`
5. Set backend env vars:
   - `AUTH_MODE=auth0` (or `hybrid`)
   - `AUTH0_DOMAIN=<YOUR_AUTH0_DOMAIN>`
   - `AUTH0_CLIENT_ID=<YOUR_AUTH0_CLIENT_ID>`
   - `AUTH0_AUDIENCE=<YOUR_AUTH0_API_AUDIENCE>` (optional)
   - `AUTH_ADMIN_EMAILS=volodymyr.ulitovskyy@gmail.com` (comma-separated allowlist)

## 6. Verify Online Portal

Run checks against deployed URLs:

```powershell
curl https://<BACKEND_URL>/health
curl https://<BACKEND_URL>/docs
```

Open frontend URL and test:
1. Sign up
2. Upload a PDF
3. Search/chat
4. Start source sync from Contracts page using Google Drive folder URL or desktop/server path

## 7. AWS Security Baseline (Optional but Recommended)

To provision production-grade security controls (WAF + SIEM archive + KMS + backups):

```bash
cd infrastructure/aws-security
terraform init
terraform plan \
  -var="environment=production" \
  -var="aws_region=us-east-1" \
  -var="cloudfront_distribution_arn=arn:aws:cloudfront::<account-id>:distribution/<dist-id>" \
  -var='protected_resource_arns=["arn:aws:rds:us-east-1:<account-id>:db:<db-id>"]'
terraform apply
```

See `infrastructure/aws-security/README.md` for full variable details.
