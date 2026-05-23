# ArgusAI

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Code style: black](https://img.shields.io/badge/code%20style-black-000000.svg)](https://github.com/psf/black)
[![Linted: ruff](https://img.shields.io/badge/lint-ruff-261230.svg)](https://github.com/astral-sh/ruff)
[![Typed: mypy](https://img.shields.io/badge/type%20checked-mypy-blue.svg)](https://mypy-lang.org/)

> **Multi-agent AI code reviewer and security auditor for GitHub.**
> Six specialist CrewAI agents – backed by tree-sitter, semgrep, bandit,
> ruff, and a deterministic verdict runner – review every pull request the
> moment it opens, post line-precise inline comments, and gate merges on
> configurable severity. Ships as a GitHub App, a drop-in Action, and a CLI.

<p align="center">
  <img src="docs/images/pr-review.svg" alt="ArgusAI review posted on a GitHub pull request" width="820"/>
</p>

---

## Why it matters

- **Real bug detection, not LLM vibes.** Security findings come from
  semgrep, bandit, ruff, radon, and a curated regex secret scanner – not
  from the LLM. The LLM only writes the prose.
- **The runner posts, not the agent.** The senior synthesizer composes a
  review body; a deterministic runner posts it with structured inline
  comments. An LLM hallucination can never accidentally approve a bad PR.
- **Multi-language by design.** Tree-sitter parses Python, JS/TS, Go,
  Rust, Java, and more from a single dependency.
- **Production-shaped.** GitHub App webhook auth (RS256 JWT + installation
  tokens), HMAC signature verification, Celery workers with retries,
  Postgres + Redis + ChromaDB, full Kubernetes manifests with HPA, and a
  Streamlit dashboard.

## Architecture

```mermaid
flowchart LR
    PR[Open PR] -->|webhook| Ingress
    subgraph Argus["FastAPI ingress :8000"]
        Ingress[POST /webhooks/github<br/>HMAC verify]
    end
    Ingress -->|enqueue| Redis[(Redis)]
    Ingress <-->|persist| PG[(PostgreSQL)]
    Redis --> Worker
    subgraph Worker["Celery worker"]
        Crew[6-agent CrewAI pipeline<br/>+ static analysis tools]
        Runner[Deterministic runner<br/>posts review w/ inline comments]
        Crew --> Runner
    end
    Runner -->|POST review| GH[(GitHub)]
    Dashboard[Streamlit dashboard] -.->|REST + JWT| Ingress
```

See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for the full design and
[`docs/AGENTS.md`](docs/AGENTS.md) for per-agent responsibilities.

## What it catches

Out of the box, ArgusAI flags:

- **Security** – SQL injection, command injection (`shell=True`), `eval()`,
  insecure deserialisation, XSS (innerHTML), missing auth checks.
- **Hygiene** – committed AWS / Stripe / GitHub / Slack / Google API keys
  and JWTs (regex backstops + entropy via `detect-secrets`).
- **Dependencies** – known-vulnerable versions in `requirements.txt` and
  `package-lock.json` (curated index; swap in OSV for production).
- **Quality** – lint violations, dead code, broad exception handling,
  cyclomatic complexity > 15.
- **Tests** – new functions and modules without corresponding test changes.
- **Performance** – N+1 queries, sync I/O in loops, missing pagination.

<p align="center">
  <img src="docs/images/dashboard.svg" alt="Streamlit dashboard showing recent reviews, verdict distribution, and metrics" width="900"/>
</p>

## Three ways to deploy

### 1. GitHub App (production, multi-tenant)

Webhook-driven; one install reviews every repo it's added to. See
[`docs/GITHUB_APP_SETUP.md`](docs/GITHUB_APP_SETUP.md) for the App
registration walkthrough.

```bash
git clone https://github.com/biswadeep-roy/argus-ai.git
cd argus-ai
cp .env.example .env      # fill OPENAI_API_KEY, GitHub App id, PEM, webhook secret
docker compose up --build  # API + worker + frontend + Postgres + Redis
# Expose http://localhost:8000/webhooks/github via ngrok or your ingress.
```

### 2. GitHub Action (any repo, zero infra)

Drop a single workflow file into any repository:

```yaml
# .github/workflows/argus.yml
on:
  pull_request: { branches: [main] }

jobs:
  argus:
    runs-on: ubuntu-latest
    permissions: { contents: read, pull-requests: write }
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.11" }
      - uses: biswadeep-roy/argus-ai/action@v1
        with:
          openai-api-key: ${{ secrets.OPENAI_API_KEY }}
          fail-on-severity: high
```

Full input reference: [`docs/ACTION_USAGE.md`](docs/ACTION_USAGE.md).

### 3. CLI (one-off, on your laptop)

```bash
pip install argus-ai
export GITHUB_PAT=ghp_xxx OPENAI_API_KEY=sk_xxx
argus review --repo biswadeep-roy/example --pr 42 --post
```

<p align="center">
  <img src="docs/images/cli-demo.svg" alt="Terminal showing argus CLI running a six-agent review and posting to GitHub" width="900"/>
</p>

## Quickstart (Docker)

The fastest path to a working stack:

```bash
git clone https://github.com/biswadeep-roy/argus-ai.git
cd argus-ai
cp .env.example .env
# Edit .env: set OPENAI_API_KEY at minimum.
docker compose up --build
```

Then open:

| Service              | URL                                    |
|----------------------|----------------------------------------|
| Streamlit dashboard  | http://localhost:8501                  |
| OpenAPI / Swagger UI | http://localhost:8000/docs             |
| Webhook ingress      | http://localhost:8000/webhooks/github  |
| Prometheus metrics   | http://localhost:8000/metrics          |

## Local development

One-command bootstrap for contributors:

```bash
./scripts/init_dev.sh   # creates .venv, installs deps, sets up pre-commit, copies .env
make migrate            # apply Alembic migrations (requires running Postgres)
make run                # FastAPI on :8000
make worker             # Celery worker (separate terminal)
make ui                 # Streamlit dashboard (separate terminal)
make test               # unit suite
make lint format type   # ruff + black + mypy
```

## Configuration

Minimum environment variables (full list in `.env.example`):

| Variable                    | Required  | Purpose                                      |
|-----------------------------|-----------|----------------------------------------------|
| `OPENAI_API_KEY`            | yes       | LLM agent backbone (gpt-4o-mini default)     |
| `GITHUB_APP_ID`             | App only  | GitHub App identifier                        |
| `GITHUB_APP_PRIVATE_KEY_PATH` | App only | Path to the PEM downloaded from GitHub      |
| `GITHUB_WEBHOOK_SECRET`     | App only  | HMAC secret configured on the App page       |
| `GITHUB_PAT`                | CLI only  | Personal access token for one-off runs       |
| `SECRET_KEY`                | yes       | Dashboard JWT signing key (32+ bytes)        |
| `DATABASE_URL`              | yes       | `postgresql+asyncpg://…`                     |
| `REDIS_URL`                 | yes       | Redis URL for the Celery broker              |

## Tech stack

| Concern          | Choice                                                              |
|------------------|---------------------------------------------------------------------|
| Agent framework  | CrewAI 0.51+ with `crewai.LLM` (litellm-backed)                   |
| LLM              | OpenAI (default `gpt-4o-mini`); any litellm-compatible model       |
| AST              | tree-sitter via `tree-sitter-languages`                            |
| SAST             | semgrep CLI, bandit lib, ruff, radon, regex secret scanner         |
| API              | FastAPI (async) + Uvicorn; HMAC-verified webhook ingress           |
| Auth (GitHub)    | RS256 App JWT → installation token (cached per worker)             |
| Database         | PostgreSQL 16 via SQLAlchemy 2 + Alembic                           |
| Queue            | Celery 5 + Redis 7 (acks-late + retries)                           |
| RAG              | ChromaDB + sentence-transformers                                   |
| UI               | Streamlit + Plotly                                                  |
| Hardening        | SlowAPI rate limits, security headers, startup validation          |
| Containers       | Multi-stage non-root Docker; healthchecks                          |
| Orchestration    | Docker Compose + Kubernetes (Deployments, Service, HPA)            |
| Observability    | structlog JSON logs, Prometheus `/metrics`, OTel scaffold          |
| CI               | GitHub Actions: lint → mypy → tests → image build → release       |

## Testing

```bash
pip install -e ".[dev]"
pytest -m "not slow"
```

The unit suite covers the diff parser, secret scanner, dependency
scanner, webhook signature verifier, schema validation, verdict
precedence, runner helpers, GitHub retry policy (per-method), inline-
comment filtering, header refresh contract, and webhook robustness on
malformed and unrecognised payloads. The integration test boots the
FastAPI app via an ASGI transport to confirm health endpoints serve.

## Documentation

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) – system design, data flow, reliability
- [`docs/AGENTS.md`](docs/AGENTS.md) – per-agent responsibilities and guardrails
- [`docs/GITHUB_APP_SETUP.md`](docs/GITHUB_APP_SETUP.md) – register and install the App
- [`docs/ACTION_USAGE.md`](docs/ACTION_USAGE.md) – drop-in workflow recipe
- [`docs/OPERATIONS.md`](docs/OPERATIONS.md) – on-call runbook, failure modes, scaling
- [`CHANGELOG.md`](CHANGELOG.md) – release history
- [`SECURITY.md`](SECURITY.md) – reporting vulnerabilities and the prod hardening checklist
- [`CONTRIBUTING.md`](CONTRIBUTING.md) – how to send patches

## Roadmap

- Real OSV.dev client in `dependency_scanner.py`
- ESLint / golangci-lint / clippy / spotbugs adapters behind the same finding schema
- Suggested-patch generation using GitHub's `suggestion` block format
- Per-repo severity rubrics via `.argus/config.yml`
- Anthropic Claude and Google Gemini support (litellm makes this trivial)

## License

MIT © Biswadeep Roy. See [`LICENSE`](LICENSE).