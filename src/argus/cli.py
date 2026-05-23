"""CLI: `argus review --repo OWNER/NAME --pr 42`.

Runs a one-off review locally without going through the API or worker.
Uses `GITHUB_PAT` for authentication. Useful for demos and self-hosting on
repos you don't want a full GitHub App installed on.
"""

from __future__ import annotations

import argparse
import json
import sys

from argus.core.logging import configure_logging, get_logger
from argus.schemas.review import ReviewRequest
from argus.tools.github_tool import GitHubClient
from argus.workers.runner import execute_review

logger = get_logger(__name__)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="argus")
    sub = parser.add_subparsers(dest="command", required=True)

    review = sub.add_parser("review", help="Run a review against an open PR")
    review.add_argument("--repo", required=True, help="OWNER/NAME")
    review.add_argument("--pr", required=True, type=int, help="Pull request number")
    review.add_argument(
        "--post",
        action="store_true",
        help="POST the synthesised review back to GitHub (otherwise print only).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    configure_logging()
    args = _build_parser().parse_args(argv)
    if args.command != "review":
        return 1

    client = GitHubClient.from_pat()
    pr = client.get_pull_request(args.repo, args.pr)
    request = ReviewRequest(
        repo_full_name=args.repo,
        pr_number=args.pr,
        installation_id=None,
        head_sha=pr["head"]["sha"],
        base_sha=pr["base"]["sha"],
    )
    result = execute_review(request, post_to_github=args.post)
    sys.stdout.write(json.dumps(result.model_dump(mode="json"), indent=2, default=str))
    return 0 if result.status.value == "completed" else 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())