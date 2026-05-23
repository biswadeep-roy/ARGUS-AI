#!/usr/bin/env bash
#
# One-shot local-dev bootstrap for ArgusAI.
#
# Usage:
#   ./scripts/init_dev.sh
#
# Idempotent — safe to re-run.
#

set -euo pipefail

say() { printf "\n\033[1;36m➜ %s\033[0m\n" "$*"; }
ok()  { printf "\033[1;32m✔ %s\033[0m\n" "$*"; }
warn(){ printf "\033[1;33m⚠ %s\033[0m\n" "$*"; }

cd "$(dirname "$0")/.."

say "1/6 Python virtualenv"
if [ ! -d ".venv" ]; then
    python3 -m venv .venv
    ok "created .venv"
else
    ok ".venv already exists"
fi

# shellcheck source=/dev/null
source .venv/bin/activate

say "2/6 Install runtime + dev deps"
pip install --upgrade pip wheel >/dev/null
pip install -e ".[dev,frontend]"
ok "deps installed"

say "3/6 Pre-commit hooks"
pre-commit install || warn "pre-commit not available — skipping"
ok "hooks installed"

say "4/6 Local .env"
if [ ! -f ".env" ]; then
    cp .env.example .env
    ok ".env created from .env.example"
    warn "Edit .env and set OPENAI_API_KEY (and GitHub keys) before running the worker."
else
    ok ".env already exists"
fi

say "5/6 Local data dirs"
mkdir -p data/chroma data/repos
ok "data dirs ready"

say "6/6 Smoke parse"
python - <<'PY'
import ast, pathlib

files = list(pathlib.Path("src").rglob("*.py")) + list(pathlib.Path("tests").rglob("*.py"))

for f in files:
    ast.parse(f.read_text(encoding="utf-8"))

print(f"✔ parsed {len(files)} files")
PY

echo
ok "Dev environment ready. Next:"
echo "  - make migrate    # apply DB migrations (requires Postgres running)"
echo "  - make run        # start the FastAPI server"
echo "  - make worker     # start the Celery worker"
echo "  - make ui         # start the Streamlit dashboard"
echo "  - make test       # run the unit test suite"
echo
echo "  - Or: docker compose up --build   (starts the entire stack)"