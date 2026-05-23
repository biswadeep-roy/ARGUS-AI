#!/usr/bin/env bash
#
# Smoke test against a running ArgusAI stack.
#
# Usage:
#   ./scripts/smoke_test.sh
#   API_BASE=https://argus.example.com ./scripts/smoke_test.sh
#

set -euo pipefail

API_BASE="${API_BASE:-http://localhost:8000}"
EMAIL="${EMAIL:-smoke+$(date +%s)@example.com}"
PASSWORD="${PASSWORD:-smoketest-password-1234}"

say() { printf "\n\033[1;36m➜ %s\033[0m\n" "$*"; }
ok()  { printf "\033[1;32m✔ %s\033[0m\n" "$*"; }

say "1/4 Liveness"
curl -fsS "$API_BASE/health" >/dev/null && ok "/health 200"

say "2/4 Version"
curl -fsS "$API_BASE/version" | grep -q '"version"' && ok "/version 200"

say "3/4 Register"
curl -fsS -X POST "$API_BASE/auth/register" \
  -H "Content-Type: application/json" \
  -d "{\"email\":\"$EMAIL\",\"password\":\"$PASSWORD\"}" >/dev/null && ok "registered $EMAIL"

say "4/4 Token"

TOKEN=$(
  curl -fsS -X POST "$API_BASE/auth/token" \
    -H "Content-Type: application/x-www-form-urlencoded" \
    -d "username=$EMAIL&password=$PASSWORD" |
    python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])'
)

[ -n "$TOKEN" ] && ok "got bearer token"

echo
ok "Smoke test passed."