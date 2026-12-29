# SyllabusSync — Production Deployment Guide

SyllabusSync is designed to remain **100% free for all students** with zero subscriptions or feature restrictions.

## Target Architecture

| Layer | Pilot / Staging | Production |
| :--- | :--- | :--- |
| **Frontend** | Vercel (static Vite build + `/api/*` rewrite) | Vercel or CDN on `app.<your-domain>` |
| **Backend API** | VPS / OCI Always Free / Container (`uvicorn`) | Dedicated VPS running `backend/Dockerfile` behind HTTPS reverse proxy (Caddy/Nginx) on `api.<your-domain>` |
| **Background / OCR Worker** | Local worker or same VPS container | Dedicated container (`python -m app.workers.runner`) w/ memory limit & `tesseract-ocr` (`eng+hin`) |
| **Database** | Neon Free (dev/pilot only — 100 CU-hrs/mo, 1 GB storage, 5 GB egress, 6h PITR, no SLA) | Managed PostgreSQL 16+ with `pgvector`, `pgcrypto`, `pg_trgm`, automated daily backups & PITR |
| **Object Storage** | Local dev fallback (`local_dev`) or Cloudflare R2 | Cloudflare R2 private bucket with S3v4 presigned PUT/GET URLs (15 min expiry) |

> **Important Note on Vercel Proxy Limits:** Vercel serverless rewrites have a **4.5 MB** request body cap. All PDF uploads use direct presigned Cloudflare R2 PUT URLs (`POST /api/v1/syllabi/uploads/initiate`), bypassing the Vercel proxy completely.

## Before Switching to Production

Replace placeholder values in `frontend/vercel.json` (`api.syllabussync.example.org` → your real API domain) and provide all required secrets via your host's secret manager (never commit `.env` files):

### Required Backend Production Environment Variables
```env
APP_ENV=production
DEBUG=false
LOG_LEVEL=INFO
DATABASE_URL=postgresql+psycopg://<user>:<pass>@<pooled-host>:5432/syllabussync
DIRECT_DATABASE_URL=postgresql+psycopg://<user>:<pass>@<direct-host>:5432/syllabussync
JWT_SECRET_KEY=<64-byte-cryptographically-random-secret>
COOKIE_SECURE=true
COOKIE_SAMESITE=lax
CORS_ALLOWED_ORIGINS=https://app.<your-domain>
FRONTEND_BASE_URL=https://app.<your-domain>

GEMINI_API_KEY=<server-side-key>
GEMINI_MODEL=gemini-3.5-flash-lite
GEMINI_EMBEDDING_MODEL=gemini-embedding-001
GEMINI_EMBEDDING_DIMENSIONS=768

YOUTUBE_API_KEY=<server-side-key>
GOOGLE_BOOKS_API_KEY=<server-side-key>

S3_ENDPOINT=https://<account-id>.r2.cloudflarestorage.com
S3_BUCKET=<private-bucket-name>
S3_ACCESS_KEY_ID=<r2-access-key>
S3_SECRET_ACCESS_KEY=<r2-secret-key>
S3_REGION=auto
```

`Settings.enforce_production_security()` automatically refuses to boot if `JWT_SECRET_KEY` is weak/short, `COOKIE_SECURE` is false, `CORS_ALLOWED_ORIGINS` contains `*`, or `DEBUG` is true. OpenAPI docs (`/docs`, `/redoc`, `/openapi.json`) are automatically disabled in production.

### Required Frontend Environment Variables
```env
VITE_API_BASE_URL=https://api.<your-domain>/api/v1
```
(Or `/api/v1` when using same-origin proxy rewrites.) Never place private API keys in `VITE_*` variables.

## Deployment Steps

1. **Provision PostgreSQL + Extensions:** Enable `pgcrypto`, `pg_trgm`, and `vector`.
2. **Run Alembic Migrations (using `DIRECT_DATABASE_URL`):**
   ```bash
   cd backend
   alembic upgrade head
   ```
3. **Build & Run Backend API:**
   ```bash
   docker build -t syllabussync-api ./backend
   docker run -d --name syllabussync-api --env-file /secure/backend.env -p 127.0.0.1:8000:8000 syllabussync-api
   ```
4. **Build & Run Dedicated Worker (with memory/CPU cap for OCR safety):**
   ```bash
   docker run -d --name syllabussync-worker --memory=1536m --cpus=1.0 --env-file /secure/backend.env syllabussync-api python -m app.workers.runner
   ```
5. **Configure HTTPS Reverse Proxy (Caddy example):**
   ```caddy
   api.<your-domain> {
     reverse_proxy 127.0.0.1:8000
   }
   ```
6. **Deploy Frontend (Vercel):**
   ```bash
   cd frontend
   npm ci
   npm run build
   ```
7. **Post-Deploy Smoke Checks:**
   - `GET https://api.<your-domain>/api/v1/health` → HTTP `200`
   - `GET https://api.<your-domain>/api/v1/health/ready` → HTTP `200`, `database_connected: true`, `pgvector_enabled: true`
   - `GET https://api.<your-domain>/docs` → HTTP `404` (disabled in production)
   - Verify `X-Content-Type-Options`, `X-Frame-Options`, `Strict-Transport-Security`, and `Permissions-Policy` headers.
   - Verify register → login → refresh rotation → syllabus upload initiate → resource discovery → dashboard → admin RBAC.

## Credentials & External Prerequisites Still Required From Operator

Deployment to live public infrastructure requires user-supplied accounts/credentials (not committed in this repository):
- Production domain & DNS records (`app.<domain>`, `api.<domain>`).
- Managed PostgreSQL with `pgvector` connection strings.
- Cloudflare R2 private bucket credentials + CORS policy allowing PUT from `https://app.<domain>`.
- VPS / container host credentials for the API & OCR worker.
- Optional transactional email credentials (`RESEND_API_KEY` or `SMTP_*`).
