#!/usr/bin/env bash
#
# Docker-fallback entrypoint for the ArgusAI Action.
# Reads $GITHUB_REPOSITORY and $GITHUB_EVENT_PATH (both injected by the
# Actions runner) to figure out which PR we're reviewing, then runs the
# argus CLI.
#

set -euo pipefail

: "${GITHUB_REPOSITORY:?missing GITHUB_REPOSITORY env}"
: "${GITHUB_EVENT_PATH:?missing GITHUB_EVENT_PATH env}"

PR_NUMBER=$(python -c "
import json, os, sys
event = json.load(open(os.environ['GITHUB_EVENT_PATH']))
pr = event.get('pull_request') or {}
n = pr.get('number')
if not n:
    print('No pull_request in event payload', file=sys.stderr)
    sys.exit(78)
print(n)
")

exec argus review --repo "$GITHUB_REPOSITORY" --pr "$PR_NUMBER" --post