"""GitHub API client wrapper used by the crew and the worker.

Two construction paths:

* ``GitHubClient.from_installation(installation_id)`` — preferred. Uses the
  GitHub App private key to mint an installation access token and refresh it
  before expiry.
* ``GitHubClient.from_pat(token)`` — fallback for CLI/standalone runs.

The class exposes the small surface we need: fetch PR metadata + diff, list
files, fetch file content at a SHA, and POST a structured review.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx
from crewai.tools import BaseTool
from pydantic import BaseModel, Field
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from argus.core.config import get_settings
from argus.core.exceptions import GitHubAPIError
from argus.core.github_auth import (
    headers_for_installation,
    headers_for_pat,
)
from argus.core.logging import get_logger

logger = get_logger(__name__)

HeadersProvider = Callable[[], dict[str, str]]


class _RetryableGitHubError(GitHubAPIError):
    """Marker subclass for failures that *should* be retried (5xx / 429 / net)."""

    code = "github_retryable_error"


def _raise_for_status(
    method: str,
    path: str,
    resp: httpx.Response,
) -> None:
    """Translate response status to either retryable or terminal exceptions.

    Three categories:
    - 429 raises ``_RateLimitedGitHubError`` (retried by BOTH GET and POST).
    - 5xx raises ``_RetryableGitHubError`` (retried by GET only — POST
      treats 5xx as terminal because the request may have actually succeeded).
    - Other 4xx raise plain ``GitHubAPIError`` and propagate immediately.
    """

    if resp.status_code < 400:
        return

    snippet = (resp.text or "")[:300]

    if resp.status_code == 429:
        logger.warning(
            "github_request_rate_limited",
            method=method,
            path=path,
        )

        raise _RateLimitedGitHubError(
            f"{method} {path} -> 429"
        )

    if resp.status_code >= 500:
        logger.warning(
            "github_request_5xx",
            method=method,
            path=path,
            status=resp.status_code,
        )

        raise _RetryableGitHubError(
            f"{method} {path} -> {resp.status_code}"
        )

    logger.warning(
        "github_request_failed",
        method=method,
        path=path,
        status=resp.status_code,
        body=snippet,
    )

    raise GitHubAPIError(
        f"{method} {path} -> {resp.status_code}"
    )


_GET_RETRY = dict(
    stop=stop_after_attempt(3),
    wait=wait_exponential(min=1, max=8),
    reraise=True,
    retry=retry_if_exception_type(
        (_RetryableGitHubError, httpx.HTTPError)
    ),
)

# POST is not idempotent — retrying a 5xx can create duplicate reviews if the
# previous attempt actually succeeded but the response itself failed.
# So POST only retries on rate limits (429) and pure network errors.
class _RateLimitedGitHubError(_RetryableGitHubError):
    code = "github_rate_limited"


_POST_RETRY = dict(
    stop=stop_after_attempt(3),
    wait=wait_exponential(min=2, max=10),
    reraise=True,
    retry=retry_if_exception_type(
        (_RateLimitedGitHubError, httpx.HTTPError)
    ),
)


@dataclass(frozen=True)
class InlineComment:
    path: str
    line: int
    body: str
    side: str = "RIGHT"  # RIGHT = post-change line in the PR


class GitHubClient:
    """Thin GitHub REST client scoped to a single auth context.

    Headers are fetched fresh on every request via :attr:`headers_provider`.
    This matters for App auth: installation tokens expire after one hour, and
    a long-running review (or one delayed by Celery retries) could otherwise
    send requests with an expired token. The provider consults the cached
    token store, which refreshes automatically when a token is near expiry.
    """

    def __init__(
        self,
        headers_provider: HeadersProvider,
        base_url: str | None = None,
    ) -> None:
        self._headers_provider = headers_provider
        self._base = (
            base_url or get_settings().github_api_url
        ).rstrip("/")

    @classmethod
    def from_installation(
        cls,
        installation_id: int,
    ) -> "GitHubClient":
        return cls(
            lambda: headers_for_installation(installation_id)
        )

    @classmethod
    def from_pat(
        cls,
        pat: str | None = None,
    ) -> "GitHubClient":
        return cls(
            lambda: headers_for_pat(pat)
        )

    # ---------- Core HTTP ----------

    # GET retries on 5xx, 429, and network errors.
    # POST is non-idempotent for review creation, so it only retries on
    # 429 and network errors.

    @retry(**_GET_RETRY)  # type: ignore[arg-type]
    def _get(
        self,
        path: str,
        *,
        accept: str | None = None,
    ) -> httpx.Response:
        headers = dict(self._headers_provider())

        if accept:
            headers["Accept"] = accept

        with httpx.Client(timeout=30.0) as client:
            resp = client.get(
                self._base + path,
                headers=headers,
            )

        _raise_for_status("GET", path, resp)

        return resp

    @retry(**_POST_RETRY)  # type: ignore[arg-type]
    def _post(
        self,
        path: str,
        *,
        json_body: dict[str, Any],
    ) -> httpx.Response:
        with httpx.Client(timeout=30.0) as client:
            resp = client.post(
                self._base + path,
                headers=self._headers_provider(),
                json=json_body,
            )

        _raise_for_status("POST", path, resp)

        return resp

    # ---------- Convenience ----------

    def get_pull_request(
        self,
        repo_full_name: str,
        pr_number: int,
    ) -> dict[str, Any]:
        return self._get(
            f"/repos/{repo_full_name}/pulls/{pr_number}"
        ).json()

    def get_pull_request_diff(
        self,
        repo_full_name: str,
        pr_number: int,
    ) -> str:
        resp = self._get(
            f"/repos/{repo_full_name}/pulls/{pr_number}",
            accept="application/vnd.github.v3.diff",
        )

        return resp.text

    def list_pull_request_files(
        self,
        repo_full_name: str,
        pr_number: int,
        per_page: int = 100,
    ) -> list[dict[str, Any]]:
        all_files: list[dict[str, Any]] = []
        page = 1

        while True:
            resp = self._get(
                f"/repos/{repo_full_name}/pulls/{pr_number}/files"
                f"?per_page={per_page}&page={page}"
            )

            batch = resp.json()

            if not batch:
                break

            all_files.extend(batch)

            if len(batch) < per_page:
                break

            page += 1

        return all_files

    def get_file_at_ref(
        self,
        repo_full_name: str,
        path: str,
        ref: str,
    ) -> str | None:
        try:
            resp = self._get(
                f"/repos/{repo_full_name}/contents/{path}?ref={ref}",
                accept="application/vnd.github.v3.raw",
            )

            return resp.text

        except GitHubAPIError:
            return None

    def submit_review(
        self,
        repo_full_name: str,
        pr_number: int,
        *,
        body: str,
        event: str,
        comments: list[InlineComment] | None = None,
    ) -> dict[str, Any]:
        """POST a pull-request review.

        Args:
            event: One of ``APPROVE``, ``REQUEST_CHANGES``, ``COMMENT``.
            comments: Optional list of inline review comments.
        """

        payload: dict[str, Any] = {
            "body": body,
            "event": event,
        }

        if comments:
            payload["comments"] = [
                {
                    "path": c.path,
                    "line": c.line,
                    "body": c.body,
                    "side": c.side,
                }
                for c in comments
            ]

        resp = self._post(
            f"/repos/{repo_full_name}/pulls/{pr_number}/reviews",
            json_body=payload,
        )

        return resp.json()


# ----------------------------------------------------------------------
# CrewAI tool wrapper — exposed to the senior synthesizer agent so it can
# post the final review back to GitHub.
# ----------------------------------------------------------------------


class GitHubReviewInput(BaseModel):
    repo_full_name: str = Field(..., min_length=3)
    pr_number: int = Field(..., ge=1)
    installation_id: int | None = None
    body: str = Field(..., min_length=10)

    event: str = Field(
        ...,
        pattern="^(APPROVE|REQUEST_CHANGES|COMMENT)$",
    )

    inline_comments: list[dict[str, Any]] = Field(
        default_factory=list
    )


class GitHubTool(BaseTool):
    name: str = "github_tool"

    description: str = (
        "Post a pull-request review to GitHub. "
        "Input JSON: `repo_full_name`, `pr_number`, "
        "`installation_id` (optional), `body`, `event` "
        "(APPROVE | REQUEST_CHANGES | COMMENT), optional "
        "`inline_comments` (array of {path, line, body})."
    )

    args_schema: type[BaseModel] = GitHubReviewInput

    def _run(
        self,
        **kwargs: Any,
    ) -> str:
        try:
            params = GitHubReviewInput(**kwargs)

        except Exception as exc:  # noqa: BLE001
            return json.dumps(
                {"error": f"Invalid input: {exc}"}
            )

        if params.installation_id is not None:
            client = GitHubClient.from_installation(
                params.installation_id
            )

        else:
            client = GitHubClient.from_pat()

        comments = [
            InlineComment(
                path=c["path"],
                line=int(c["line"]),
                body=c["body"],
            )
            for c in params.inline_comments
            if "path" in c and "line" in c and "body" in c
        ]

        try:
            data = client.submit_review(
                params.repo_full_name,
                params.pr_number,
                body=params.body,
                event=params.event,
                comments=comments or None,
            )

            return json.dumps(
                {
                    "submitted": True,
                    "review_id": data.get("id"),
                }
            )

        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "github_review_post_failed",
                error=str(exc),
            )

            return json.dumps(
                {
                    "error": f"Failed to post review: {exc}"
                }
            )