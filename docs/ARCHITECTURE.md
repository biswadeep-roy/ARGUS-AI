# ArgusAI — Architecture

## System overview

ArgusAI is a multi-tenant code-review platform. A user opens a pull request
on any GitHub repo where the App is installed. GitHub posts a webhook to
`/webhooks/github`. ArgusAI verifies the HMAC signature, persists a pending
`Review`, and enqueues a Celery task. The worker performs static analysis
deterministically, hands the structured findings to a CrewAI crew for
synthesis and inline-comment phrasing, and POSTs the resulting review to
GitHub via the installation-scoped token.

## Why this design

**Static analysis runs outside the LLM hot path.** The LLM is bad at
finding security bugs but good at writing clear comments. We let semgrep,
bandit, ruff, radon, and the secret scanner do the bug-finding; we let the
LLM agents do the synthesis. This makes results deterministic (the same PR
on the same SHA produces the same findings every time) and cheap (LLM tokens
are spent only on phrasing, not on every line of code).

**Tree-sitter for multi-language understanding.** Tree-sitter gives us
real ASTs in 30+ languages with a single dependency. We use it to extract
function and class lists, line counts, and risky-call sites so the agents
can reason structurally rather than via regex on diffs.

**GitHub App + Action duality.** The App is the production deployment:
multi-tenant, webhook-driven, single Argus install reviews many repos. The
Action is the BYO-runner alternative: drop into any workflow without
hosting infrastructure. Both share the same code path
(`workers/runner.py:execute_review`).

**Verdict escalation.** The LLM proposes a verdict (`APPROVE` /
`REQUEST_CHANGES` / `COMMENT`); the runner escalates to `REQUEST_CHANGES`
if static analysis found any blocking finding the LLM tried to wave away.
Safety net by construction.

## GitHub App auth flow

```text
ArgusAI                                  GitHub
   |                                        |
   | sign App JWT (RS256, 9 min lifetime, iss=App ID)
   |--- POST /app/installations/{id}/access_tokens --->|
   |<--- {token, expires_at} (1h install token) ------|
   |
   | cache token per installation_id
   |
   | use installation token for every PR/repo call
   |--- GET /repos/.../pulls/N (diff, files) --------->|
   |--- POST /repos/.../pulls/N/reviews -------------->|
```

The token cache is process-local and thread-safe; each Celery worker holds
its own. Tokens last an hour; we refresh with 60s of leeway.

## Webhook ingress

`POST /webhooks/github` verifies the `X-Hub-Signature-256` HMAC against the
configured webhook secret using a constant-time comparison, then validates
the payload with `schemas/webhook.py:PullRequestEvent`. Only `opened`,
`synchronize`, `reopened`, and `ready_for_review` events on non-draft PRs
trigger a review.

The handler returns `202 Accepted` quickly so GitHub doesn't retry; all
heavy work happens on the Celery worker.

## Static-analysis pipeline (deterministic)

1. Fetch unified diff via GitHub API.
2. Parse diff with `unidiff` → list of changed files + added line numbers.
3. Filter out vendored / build / huge diffs.
4. Download post-change content for each changed file via
   `/repos/{}/contents/{path}?ref={head_sha}` (raw accept header).
5. Run analysers in-process:
   - `semgrep` subprocess (auto config + custom `data/rules/`)
   - `bandit` library on Python files
   - `ruff` subprocess
   - secret scanner (curated regex + detect-secrets)
   - dependency scanner (curated OSV-style index)
   - `radon` cyclomatic complexity
6. Normalise paths; filter findings to the PR-touched line set
   (with exceptions for dep/secret findings that should surface always).
7. Deduplicate by `(path, line, rule_id)`, keep highest-confidence.

## LLM crew (synthesis only)

Six agents, sequential pipeline with context fan-in:

| Agent | Tools |
|---|---|
| Diff Architect | tree_sitter_tool |
| Security Auditor | semgrep, bandit, secret_scanner, dependency_scanner |
| Code Quality Critic | ruff, complexity |
| Test Coverage | tree_sitter (test-file analysis) |
| Performance | complexity, tree_sitter |
| Senior Synthesizer | knowledge_base (RAG), github_tool |

The senior synthesizer calls `github_tool` exactly once at the end to
POST the review.

## Reliability

- Webhook idempotency: GitHub retries deliveries; we accept duplicates and
  let Celery's at-most-once delivery (with `task_acks_late` + retries)
  handle the work.
- `task_acks_late + task_reject_on_worker_lost` so crashed workers don't
  drop reviews.
- Celery auto-retry with exponential backoff for transient errors.
- Healthchecks on every container (API liveness/readiness, Postgres,
  Redis, frontend).

## Security

- HMAC-SHA256 webhook signature verification (constant-time compare).
- RS256 GitHub App JWTs, ≤10-minute lifetime; never logged.
- Installation tokens cached process-locally; never persisted.
- Bcrypt password hashing for dashboard users.
- Short-lived JWT access tokens for the dashboard API.
- Security-headers middleware (HSTS, X-Frame-Options, etc.).
- Rate limits on `/auth/register`, `/auth/token`, and global default.
- Container images run as a non-root user.
- Startup config validation refuses to boot in production with weak
  `SECRET_KEY`, missing LLM key, or default webhook secret.

## Observability

- structlog JSON logs in production, pretty console in dev.
- Prometheus `/metrics` (multi-process aware when configured).
- OpenTelemetry tracer scaffold in `utils/observability.py`.

## Scaling

API and worker are stateless and horizontally scalable. The HPA in
`k8s/api-deployment.yaml` auto-scales on CPU. Each worker holds its own
installation-token cache, so adding workers does not multiply GitHub API
calls beyond the underlying review rate.