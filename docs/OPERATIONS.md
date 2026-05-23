# Operations runbook

How to operate ArgusAI in production. Targeted at the on-call engineer
who is paged at 2 AM.

## Health endpoints

| Endpoint | Use | Expected response |
|---|---|---|
| `GET /health` | Liveness probe (k8s) | `200 {"status":"ok"}` |
| `GET /ready` | Readiness probe (k8s service membership) | `200 {"status":"ready"}` or `503` with per-check info |
| `GET /version` | Build sanity check | JSON with `version`, `python`, `llm_model` |
| `GET /metrics` | Prometheus scrape | `text/plain` in OpenMetrics format |

## Common failures

### Webhook deliveries failing with 401

The HMAC signature didn't match. Check that
`GITHUB_WEBHOOK_SECRET` in your `.env` (or k8s Secret) matches the secret
configured on the GitHub App page. Rotate one to match.

### Reviews stuck in `pending`

The Celery worker isn't picking up jobs.

```bash
docker compose logs worker --tail=200
```

Common causes:

- Redis unreachable — check `docker compose ps`, restart `redis` if down.
- Worker container crashed at startup — look for an exception in the logs.
- Typically a missing env var (e.g. `OPENAI_API_KEY` unset in production
  triggers a fatal `ConfigurationError`).
- Worker is busy with a long review — wait or scale up worker replicas.

### Reviews completing as `failed`

Inspect the failing review. Note that `DATABASE_URL` carries the
SQLAlchemy `+asyncpg` driver tag that `psql` does not understand —
strip it (or use `SYNC_DATABASE_URL` after stripping `+psycopg2`).

```bash
# Quick one-liner to give psql a clean URL:
PSQL_URL=$(python -c "import os, re; print(re.sub(r'\\+[a-z0-9]+', '', os.environ['DATABASE_URL']))")

psql "$PSQL_URL" -c \
"SELECT id, error, duration_seconds FROM reviews ORDER BY created_at DESC LIMIT 5;"
```

The `error` column has the exception text. Common causes:

- `GitHub API: GET /repos/... -> 401`: installation token expired or
  revoked. ArgusAI now refreshes tokens per request, so this should be
  rare; if it persists, regenerate the private key on the App page.
- `GitHub API: ... -> 422` on review POST: an inline comment targeted a
  line not in the diff. The runner now retries body-only on failure, but
  log this as a real bug and fix the offending detector.
- `Insufficient quota` from the LLM provider: increase your monthly cap
  or switch model via `LLM_MODEL` env.

### Rate limited by GitHub

Symptom: `429` retries are exhausted, reviews fail.

Mitigation:

- The default GitHub App has 5000 req/hour per installation. A normal
  review uses ~10 requests, so 500 reviews/hour per repo.
- Scale down concurrency (`--concurrency` flag on the worker) if
  multiple workers are racing each other.
- Move to GitHub Enterprise rate limits if needed.

### LLM costs spiking

Check the most recent reviews' duration:

```bash
psql "$DATABASE_URL" -c \
"SELECT id, duration_seconds, status FROM reviews ORDER BY created_at DESC LIMIT 20;"
```

Long durations correlate with token usage. Options:

- Switch `LLM_MODEL` to a smaller model (`gpt-4o-mini` is the default).
- Lower `max_iter` on the noisiest agent in `agents/factory.py`.
- Cap PR size — refuse to review diffs over N changed files.

## Scaling

### API tier

Stateless. Scale horizontally via the HPA in `k8s/api-deployment.yaml`.
Target 70% CPU; bursts handled by 2-10 replicas by default.

### Worker tier

Stateless. Scale based on Celery queue depth:

```bash
# Queue depth in Redis
docker compose exec redis redis-cli LLEN celery
```

Add worker replicas if depth grows. Each replica handles
`--concurrency` jobs in parallel (default 2).

### Postgres

Standard. Use a managed service in production (RDS, Cloud SQL, Aurora).
The schema is small; index growth is dominated by the `findings` table.
Vacuum and analyse weekly.

### Redis

Single instance is fine for hundreds of repos. Replicate when latency
matters more than cost.

## Backup & recovery

- **Database**: nightly logical dump (`pg_dump`). Findings older than 6
  months can be archived to cold storage; you mostly only need recent
  data for the dashboard.
- **ChromaDB**: stored in a volume. Back up the chroma persistence
  directory; it's a SQLite-backed file, easy to snapshot.
- **GitHub App private key**: stored only in secrets — never in source.
  Save a copy in a password manager so you can re-deploy after a key
  rotation.

## Key rotation

| Secret | Rotation procedure |
|---|---|
| `SECRET_KEY` (dashboard) | Generate new value, redeploy; all dashboard JWTs invalidate |
| `OPENAI_API_KEY` | Generate on platform.openai.com → update env → restart |
| `GITHUB_APP_PRIVATE_KEY` | GitHub App page → generate new key → update secret → restart |
| `GITHUB_WEBHOOK_SECRET` | Generate strong random → update on App page AND in env atomically |

## Useful queries

```sql
-- Reviews completed in the last 24 hours, by verdict:
SELECT verdict, count(*) FROM reviews
WHERE completed_at > now() - interval '24 hours'
GROUP BY verdict;

-- Slowest reviews of the past week:
SELECT id, pr_number, duration_seconds FROM reviews
WHERE completed_at > now() - interval '7 days'
ORDER BY duration_seconds DESC NULLS LAST LIMIT 20;

-- Most common findings:
SELECT rule_id, count(*) FROM findings
GROUP BY rule_id ORDER BY count DESC LIMIT 20;
```

## When everything breaks

`docker compose down && docker compose up --build` is the equivalent of
turning it off and on again. The DB volume is named so data persists.