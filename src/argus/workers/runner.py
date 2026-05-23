"""Run a single review end-to-end.

Used by the Celery task. Steps:

1. Fetch PR metadata + unified diff via GitHub.
2. Parse the diff with :mod:`argus.utils.diff_parser`.
3. Download new-content for changed files into a temp dir.
4. Run the static-analysis tools (semgrep, bandit, ruff, secret scanner,
   dependency scanner, complexity) directly, in-process.
5. Hand the structured findings + diff context to the CrewAI crew which uses
   the LLM only for synthesis.
6. POST the final review to GitHub.

Keeping static analysis out of the LLM hot path makes results deterministic
and cheap; the crew only spends tokens on synthesis and inline phrasing.
"""

from __future__ import annotations

import shutil
import tempfile
import time
from pathlib import Path
from uuid import UUID, uuid4

from argus.core.config import get_settings
from argus.core.exceptions import GitHubAPIError
from argus.core.logging import get_logger
from argus.crews import CodeReviewCrew
from argus.schemas.finding import Finding
from argus.schemas.review import ReviewRequest, ReviewResult, ReviewStatus, ReviewVerdict
from argus.tools.bandit_tool import run_bandit
from argus.tools.complexity_tool import measure as run_complexity
from argus.tools.dependency_scanner import  scan as run_deps
from argus.tools.github_tool import GitHubClient, InlineComment
from argus.tools.ruff_tool import  run_ruff
from argus.tools.secret_scanner import  scan as run_secrets
from argus.tools.semgrep_tool import  run_semgrep
from argus.utils.diff_parser import (
    EXT_TO_LANG,
    changed_line_set,
    files_to_review,
    parse_diff,
)

logger = get_logger(__name__)

# Hard cap so a 50MB minified JS file doesn't drown the worker.
_MAX_FILE_BYTES = 1_000_000

# Extensions we positively recognise. Anything outside this set is skipped -
# binary blobs (PNG, ZIP, etc.) and arbitrary text files we don't analyse.
_REVIEWABLE_EXTENSIONS = (
    set(EXT_TO_LANG.keys())
    | {".md", ".txt", ".cfg", ".ini", ".toml", ".json", ".lock"}
)


def _client_for(request: ReviewRequest) -> GitHubClient:
    if request.installation_id is not None:
        return GitHubClient.from_installation(request.installation_id)
    return GitHubClient.from_pat()


def _is_reviewable(path: str) -> bool:
    """Filter out binary blobs and unsupported types before we even fetch."""
    lower = path.lower()
    # Lockfile names we explicitly inspect by name (no extension match).
    if any(lower.endswith(p) for p in ("requirements.txt", "package-lock.json")):
        return True
    for ext in _REVIEWABLE_EXTENSIONS:
        if lower.endswith(ext):
            return True
    return False


def _materialise_changed_files(
    client: GitHubClient, request: ReviewRequest, target_dir: Path
) -> list[Path]:
    """Download the new (post-change) content of each changed file.

    Filters:
     * Skip files marked `removed`.
     * Skip unsupported extensions (binaries, images, archives, etc.).
     * Skip files whose blob size exceeds `_MAX_FILE_BYTES`.
    """
    files_meta = client.list_pull_request_files(request.repo_full_name, request.pr_number)
    paths: list[Path] = []
    for meta in files_meta:
        path = meta.get("filename")
        status = meta.get("status")
        if not path or status == "removed":
            continue
        if not _is_reviewable(path):
            logger.debug("skipping_unreviewable_file", path=path)
            continue
        # GitHub provides additions/deletions but not raw size on this endpoint;
        # `changes` is a rough proxy.
        if int(meta.get("changes") or 0) > 10_000:
            logger.info("skipping_huge_file", path=path, changes=meta.get("changes"))
            continue

        content = client.get_file_at_ref(request.repo_full_name, path, request.head_sha)
        if content is None:
            continue
        if len(content.encode("utf-8", errors="ignore")) > _MAX_FILE_BYTES:
            logger.info("skipping_oversized_file", path=path)
            continue

        out = target_dir / path
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(content, encoding="utf-8")
        paths.append(out)
    return paths


def _run_static_analysis(target_dir: Path, allowed_lines: set[tuple[str, int]]) -> list[Finding]:
    """Run every static analyser and filter to PR-changed lines."""
    settings = get_settings()
    raw: list[Finding] = []
    if settings.enable_semgrep:
        raw.extend(run_semgrep(str(target_dir), config=settings.semgrep_config))
    if settings.enable_bandit:
        raw.extend(run_bandit(str(target_dir)))
    if settings.enable_ruff:
        raw.extend(run_ruff(str(target_dir)))
    if settings.enable_secret_scanner:
        raw.extend(run_secrets(str(target_dir)))
    raw.extend(run_deps(str(target_dir)))
    raw.extend(run_complexity(str(target_dir)))

    # Normalise paths to be relative to the target dir so they match the diff.
    out: list[Finding] = []
    base = target_dir.resolve()
    for f in raw:
        try:
            rel = str(Path(f.file_path).resolve().relative_to(base))
        except (ValueError, OSError):
            rel = f.file_path
        # Keep finding if it's in the PR-touched line set, OR is a non-line-precise
        # finding (deps, secrets we want to surface either way).
        if (rel, f.line_start) in allowed_lines or f.tool in (
            "argus.deps",
            "argus.secret_scanner",
        ):
            out.append(f.model_copy(update={"file_path": rel}))
            
    return _deduplicate(out)


def _deduplicate(findings: list[Finding]) -> list[Finding]:
    """Merge findings that target the same (path, line, rule_id)."""
    seen: dict[tuple[str, int, str | None], Finding] = {}
    for f in findings:
        key = (f.file_path, f.line_start, f.rule_id)
        if key not in seen:
            seen[key] = f
        else:
            # Keep the higher-confidence one.
            if f.confidence > seen[key].confidence:
                seen[key] = f
                
    return sorted(
        seen.values(),
        key=lambda x: (x.severity.value, x.file_path, x.line_start),
    )


def _inline_comments(
    findings: list[Finding],
    *,
    allowed_lines: set[tuple[str, int]] | None = None,
    limit: int = 20,
) -> list[InlineComment]:
    """Convert structured findings into GitHub inline review comments.

    GitHub's review API rejects inline comments whose `(path, line)` is not
    part of the PR's diff with HTTP 422 "Line is not part of the diff"; that
    error would fail the entire review POST. So when `allowed_lines` is
    provided we filter to only findings whose `(file_path, line_start)` is
    in the changed-line set. Findings on lines outside the diff are dropped
    from the inline view but still appear in the review body summary.

    The result is capped at `limit` so a single noisy file does not flood a
    PR; higher-severity items are kept preferentially.
    """
    order = {"critical": 0, "high": 1, "medium": 2, "low": 3, "nit": 4}
    eligible = findings
    if allowed_lines is not None:
        eligible = [f for f in findings if (f.file_path, f.line_start) in allowed_lines]

    sorted_findings = sorted(
        eligible,
        key=lambda f: (order.get(f.severity.value, 5), f.file_path, f.line_start),
    )[:limit]

    out: list[InlineComment] = []
    for f in sorted_findings:
        title = f.title.strip()
        tag = f.severity.value.upper()
        rule = f"{f.rule_id}" if f.rule_id else f"{f.tool}"
        body = f"**[{tag}]** {title} (`{rule}` · `{f.tool}`)\n\n{f.message}"
        out.append(InlineComment(path=f.file_path, line=f.line_start, body=body))
        
    return out


def execute_review(
    request: ReviewRequest,
    *,
    review_id: UUID | None = None,
    post_to_github: bool = False,
) -> ReviewResult:
    """End-to-end pipeline: fetch -> analyse -> synthesise -> (optionally) post.

    Args:
        request: validated review request.
        review_id: pre-allocated id (so callers can persist before completion).
        post_to_github: when True, the runner POSTs the synthesised review to
            GitHub (with structured inline comments). When False, the result is
            returned without any side effect – useful for dry runs and tests.
    """
    review_id = review_id or uuid4()
    started = time.time()
    workdir = Path(tempfile.mkdtemp(prefix="argus-"))
    try:
        client = _client_for(request)
        diff_text = client.get_pull_request_diff(request.repo_full_name, request.pr_number)
        changed_files = parse_diff(diff_text)
        reviewable = files_to_review(changed_files)
        allowed = changed_line_set(reviewable)

        _ = _materialise_changed_files(client, request, workdir)

        static_findings = _run_static_analysis(workdir, allowed)

        crew = CodeReviewCrew(workdir=workdir.parent / "argus-crews")
        crew_result = crew.run(request, review_id=review_id, checkout_dir=workdir)

        # Verdict escalation: if static analysis flagged something blocking,
        # override the LLM's verdict (even if it tried to APPROVE).
        verdict = crew_result.verdict
        has_blocking = any(f.is_blocking for f in static_findings)
        if has_blocking and verdict in (ReviewVerdict.APPROVE, None):
            verdict = ReviewVerdict.REQUEST_CHANGES
        if not static_findings and verdict is None:
            verdict = ReviewVerdict.APPROVE
        if verdict is None:
            verdict = ReviewVerdict.COMMENT

        if post_to_github:
            try:
                inline = _inline_comments(static_findings, allowed_lines=allowed) or None
                client.submit_review(
                    request.repo_full_name,
                    request.pr_number,
                    body=crew_result.summary_text or "ArgusAI review.",
                    event=verdict.value,
                    comments=inline,
                )
            except Exception as exc:  # noqa: BLE001 - posting is best-effort
                logger.warning("github_post_failed", error=str(exc))
                # Last-ditch retry without inline comments – many 422 errors
                # are due to a single bad line reference, so try once more
                # with only the body summary.
                try:
                    client.submit_review(
                        request.repo_full_name,
                        request.pr_number,
                        body=crew_result.summary_text or "ArgusAI review.",
                        event=verdict.value,
                        comments=None,
                    )
                except Exception as exc2:  # noqa: BLE001
                    logger.warning("github_post_retry_failed", error=str(exc2))

        return ReviewResult(
            id=review_id,
            status=ReviewStatus.COMPLETED,
            request=request,
            verdict=verdict,
            summary_text=crew_result.summary_text,
            findings=static_findings,
            metrics=crew_result.metrics or {},
            duration_seconds=time.time() - started,
        )
    except GitHubAPIError as exc:
        logger.exception("github_api_failure", review_id=str(review_id))
        return ReviewResult(
            id=review_id,
            status=ReviewStatus.FAILED,
            request=request,
            error=f"GitHub API: {exc}",
            duration_seconds=time.time() - started,
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception("review_runner_failed", review_id=str(review_id))
        return ReviewResult(
            id=review_id,
            status=ReviewStatus.FAILED,
            request=request,
            error=str(exc),
            duration_seconds=time.time() - started,
        )
    finally:
        shutil.rmtree(workdir, ignore_errors=True)