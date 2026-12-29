# SyllabusSync — Backup, Migration & Recovery Runbook

## 1. Automated PostgreSQL Backups

Take encrypted logical backups daily using `DIRECT_DATABASE_URL`:

```bash
pg_dump --format=custom --no-owner --no-privileges \
  --file="syllabussync_$(date -u +%Y%m%dT%H%M%SZ).dump" \
  "$DIRECT_DATABASE_URL"
```

Store backup artifacts in a **separate private encrypted bucket** (never public, never in Git) with a 30-day retention policy. For production, also enable provider-managed continuous PITR (Point-in-Time Recovery).

## 2. Database Restore Procedure

Always restore into a **clean staging database first** to verify integrity before swapping traffic:

```bash
psql "$RESTORE_ADMIN_URL" -c "CREATE EXTENSION IF NOT EXISTS pgcrypto;"
psql "$RESTORE_ADMIN_URL" -c "CREATE EXTENSION IF NOT EXISTS pg_trgm;"
psql "$RESTORE_ADMIN_URL" -c "CREATE EXTENSION IF NOT EXISTS vector;"
pg_restore --no-owner --no-privileges --clean --if-exists \
  --dbname="$RESTORE_DATABASE_URL" \
  syllabussync_YYYYMMDDTHHMMSSZ.dump
```

Verify post-restore invariants:
- `alembic current` matches expected head (`0012_deferred_fks_and_triggers`).
- Confirm all 40 application tables exist and `embedding_profiles` has both active 768d profiles.
- Verify `coverage_evidence` immutability triggers and `admin_activity_logs` append-only trigger remain active.
- Run `GET /api/v1/health/ready` against the restored DB.

## 3. Object Storage (Cloudflare R2) Backups

- Keep buckets **private** (block all public access).
- Enable bucket versioning or scheduled replication to a secondary private bucket for uploaded syllabus PDFs and stored compliant transcripts (`transcripts/{resource_id}/{sha256}.txt`).
- Apply lifecycle cleanup for abandoned temporary upload prefixes older than 7 days.

## 4. Safe Migration Checklist

1. Take a pre-migration `pg_dump` snapshot.
2. Test `alembic upgrade head` on a staging clone first.
3. Run migrations using `DIRECT_DATABASE_URL` (never pooled PgBouncer transaction mode).
4. Monitor `background_jobs` queue and `/api/v1/health/ready` after deploy.

## 5. Worker Crash / Stale Job Recovery

`app.workers.runner` automatically calls `job_queue_service.recover_stale_locks()` on each poll cycle:
- Jobs stuck in `running` past `WORKER_STALE_LOCK_SECONDS` (default `600s`) are automatically re-queued if `attempts < max_attempts`, or marked `failed` with a sanitized error message if attempts are exhausted.
- Check failed jobs with:
  ```sql
  SELECT id, job_type, attempts, max_attempts, last_error, updated_at
  FROM background_jobs
  WHERE status = 'failed'
  ORDER BY updated_at DESC
  LIMIT 25;
  ```
