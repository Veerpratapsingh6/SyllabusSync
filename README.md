# SyllabusSync

**Your Syllabus. Your Resources. Your Learning Path.**

SyllabusSync is a completely free, AI-powered, multi-university learning resource discovery and evidence-based syllabus coverage platform built to help university students see what resources actually cover their syllabus, what is partially covered, what is confirmed missing, and what remains unverified.

> **Free for Students:** Zero subscriptions, zero paywalls, zero paid-only student features.

## Design System — Charcoal Black + Muted Teal + Soft Silver

| Token | Hex | Role |
| :--- | :--- | :--- |
| Main background | `#141719` | Page canvas (`bg-canvas`) & dark text on `#55B8A7` buttons |
| Subtle surfaces | `#1A2022` | Sidebar, headers, inputs (`bg-surface`) |
| Card background | `#202729` | Cards, modals, drawers (`bg-card`) |
| Borders | `#354143` | Subtle 1px dividers (`border-line`) |
| Primary accent | `#55B8A7` | Muted Teal CTAs & active states (`accent-teal`) |
| Secondary accent | `#287D70` | Deep Teal hover & secondary buttons (`accent-deep`) |
| Main text | `#F0F2F1` | Soft Silver primary typography (`text-silver`) |
| Secondary text | `#A7B0B0` | Labels & helper text (`text-muted`) |

## Tech Stack

- **Frontend:** React.js (JavaScript), Vite, Tailwind CSS, React Router, Axios
- **Backend:** Python, FastAPI (`130` paths / `148` ops), SQLAlchemy 2.0, Pydantic v2, Alembic (`12` reversible migrations, `40` tables)
- **Database:** PostgreSQL 16/18 + `pgvector`, `pgcrypto`, `pg_trgm`
- **AI & Docs:** Google Gemini (`gemini-3.5-flash-lite` + `gemini-embedding-001`, 768 dims, manually L2-normalized), PyMuPDF, Tesseract OCR (`eng+hin`)
- **External Integrations:** Official YouTube Data API v3 (isolated search/general quotas, caption boolean check only — zero scraping), NPTEL/SWAYAM curated CSV import, Google Books API, Open Library API (keyless)
- **Storage:** Cloudflare R2 (private bucket, S3v4 presigned PUT/GET) with local dev fallback

## Quick Start

### Option A — Docker Compose
```bash
cp .env.example .env
cp backend/.env.example backend/.env
cp frontend/.env.example frontend/.env
docker compose up --build
```

### Option B — Native Local Setup
```bash
# Backend
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate
pip install -r requirements.txt -r requirements-dev.txt
cp .env.example .env
alembic upgrade head
uvicorn app.main:app --reload

# Dedicated background / OCR worker (separate terminal)
python -m app.workers.runner

# Frontend (separate terminal)
cd frontend
npm install
npm run dev
```

- Frontend: `http://localhost:5173`
- Health: `http://localhost:8000/api/v1/health`
- Readiness (DB + `pgvector`): `http://localhost:8000/api/v1/health/ready`
- OpenAPI Docs (dev only): `http://localhost:8000/docs`

## Testing & Verification Commands

```bash
# Backend lint & complete pytest suite (Phases 0-10)
cd backend
ruff check app alembic scripts tests
pytest -v

# Frontend lint & production build
cd frontend
npm run lint
npm run build
```

## Documentation

- [docs/PROGRESS.md](docs/PROGRESS.md) — Phase-by-phase progress & verified test counts
- [docs/API_OVERVIEW.md](docs/API_OVERVIEW.md) — Complete API & 21-page inventory
- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) — Pilot & production deployment guide
- [docs/BACKUP_RECOVERY.md](docs/BACKUP_RECOVERY.md) — PostgreSQL & R2 backup/recovery runbook
- [MASTER_PROMPT.md](MASTER_PROMPT.md) — Authoritative project specification

## Known Limitations

- Live **Tier-1 transcript LLM coverage verification** awaits genuine legally compliant transcripts ingested into `resource_transcripts` (zero transcripts fabricated).
- **Production deployment** (Vercel + VPS API/worker + managed PostgreSQL + Cloudflare R2) is configured and documented in `docs/DEPLOYMENT.md`; live public deployment requires operator-supplied domains and cloud credentials.
- Notifications use database-backed polling (`GET /notifications`) rather than WebSocket push.
