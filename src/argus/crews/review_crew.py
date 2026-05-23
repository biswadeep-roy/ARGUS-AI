"""The code-review crew.

Pipeline (sequential, with context fan-in):

    Diff Architect
        ├─► Security Auditor
        ├─► Code Quality Critic
        ├─► Test Coverage Analyst
        └─► Performance Reviewer
                              └─► Senior Synthesizer → GitHub review
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from crewai import Crew, Process, Task

from argus.agents import (
    build_code_quality_critic,
    build_diff_architect,
    build_performance_reviewer,
    build_security_auditor,
    build_senior_synthesizer,
    build_test_coverage_analyst,
)
from argus.core.logging import get_logger
from argus.schemas.review import (
    ReviewRequest,
    ReviewResult,
    ReviewStatus,
    ReviewVerdict,
)

logger = get_logger(__name__)


class CodeReviewCrew:
    """Six-agent code-review pipeline."""

    def __init__(self, *, workdir: str | Path = "./data/repos") -> None:
        self.workdir = Path(workdir)
        self.workdir.mkdir(parents=True, exist_ok=True)

        self.diff_architect = build_diff_architect()
        self.security_auditor = build_security_auditor()
        self.code_quality_critic = build_code_quality_critic()
        self.test_coverage_analyst = build_test_coverage_analyst()
        self.performance_reviewer = build_performance_reviewer()
        self.senior_synthesizer = build_senior_synthesizer()

    def run(
        self,
        request: ReviewRequest,
        *,
        review_id: UUID | None = None,
        checkout_dir: Path | None = None,
    ) -> ReviewResult:
        """Run the crew on a checked-out PR.

        Args:
            request: validated review request.
            checkout_dir: local path containing the PR's working tree.
        """

        review_id = review_id or uuid4()
        started = time.time()

        logger.info(
            "review_started",
            review_id=str(review_id),
            repo=request.repo_full_name,
            pr=request.pr_number,
        )

        ckdir = checkout_dir or (self.workdir / str(review_id))
        ckdir.mkdir(parents=True, exist_ok=True)

        tasks = self._build_tasks(request, ckdir)

        crew = Crew(
            agents=[
                self.diff_architect,
                self.security_auditor,
                self.code_quality_critic,
                self.test_coverage_analyst,
                self.performance_reviewer,
                self.senior_synthesizer,
            ],
            tasks=tasks,
            process=Process.sequential,
            verbose=True,
            memory=False,
            max_rpm=30,
        )

        try:
            crew.kickoff()

        except Exception as exc:  # noqa: BLE001
            logger.exception("crew_failed", review_id=str(review_id))

            return ReviewResult(
                id=review_id,
                status=ReviewStatus.FAILED,
                request=request,
                error=str(exc),
                duration_seconds=time.time() - started,
            )

        duration = time.time() - started

        summary_text = _task_output(tasks[-1]) or ""
        verdict = _verdict_from_text(summary_text)

        result = ReviewResult(
            id=review_id,
            status=ReviewStatus.COMPLETED,
            request=request,
            verdict=verdict,
            summary_text=summary_text,
            metrics={
                "diff_architect": _task_output(tasks[0]),
                "security_audit": _task_output(tasks[1]),
                "quality_review": _task_output(tasks[2]),
                "coverage_review": _task_output(tasks[3]),
                "performance_review": _task_output(tasks[4]),
            },
            duration_seconds=duration,
        )

        logger.info(
            "review_completed",
            review_id=str(review_id),
            verdict=verdict.value if verdict else None,
            duration_seconds=round(duration, 2),
        )

        return result

    def _build_tasks(
        self,
        request: ReviewRequest,
        ckdir: Path,
    ) -> list[Task]:

        repo = request.repo_full_name
        pr = request.pr_number
        install_id = request.installation_id

        diff_task = Task(
            description=(
                f"Analyse the diff for PR #{pr} in repo '{repo}' "
                f"(head SHA {request.head_sha[:7]}). "
                f"Local checkout is at '{ckdir}'. "
                "For each changed file, run the tree_sitter_tool on the new "
                "content to extract function/class lists, line counts, risky "
                "API call sites, and parse-error status. Output a structured "
                "markdown map of the diff."
            ),
            expected_output=(
                "Markdown: 'Changed files' (table: path | lang | +lines | -lines), "
                "'Risky call sites' (list), 'Functions modified' (top 10), "
                "'Parse warnings' (if any)."
            ),
            agent=self.diff_architect,
        )

        security_task = Task(
            description=(
                f"Audit the changed code in '{ckdir}' for security issues. "
                "Run semgrep_tool, secret_scanner_tool, dependency_scanner_tool, "
                "and bandit_tool on Python files. Aggregate findings; for each, "
                "include file path, line, severity "
                "(critical/high/medium/low), rule_id, "
                "and a one-paragraph explanation."
            ),
            expected_output=(
                "Markdown table of findings, then a one-line risk verdict."
            ),
            agent=self.security_auditor,
            context=[diff_task],
        )

        quality_task = Task(
            description=(
                f"Review code quality of the changes in '{ckdir}'. "
                "Run ruff_tool and complexity_tool. "
                "Distinguish blocking issues from nits. "
                "Suggest concrete refactors for any function exceeding "
                "cyclomatic complexity 15."
            ),
            expected_output=(
                "Markdown: 'Blocking issues', 'Nits', 'Suggested refactors'."
            ),
            agent=self.code_quality_critic,
            context=[diff_task],
        )

        coverage_task = Task(
            description=(
                "Identify any functions or modules introduced or modified by "
                "the PR that lack test coverage. "
                "Use tree_sitter_tool on test files in the checkout "
                "to confirm reference status. "
                "Suggest specific test cases for untested symbols."
            ),
            expected_output=(
                "Markdown: 'Untested symbols' (table) + "
                "'Proposed test cases'."
            ),
            agent=self.test_coverage_analyst,
            context=[diff_task],
        )

        perf_task = Task(
            description=(
                "Spot performance antipatterns in the changed code: "
                "N+1 patterns, sync I/O in loops, hot-path allocations, "
                "missing indexes, missing pagination. "
                "Use complexity_tool and tree_sitter_tool "
                "to find candidates."
            ),
            expected_output=(
                "Markdown: list of antipatterns with file:line and rationale."
            ),
            agent=self.performance_reviewer,
            context=[diff_task],
        )

        memo_task = Task(
            description=(
                "Synthesise the upstream findings into a single GitHub review "
                f"for '{repo}' PR #{pr}. "
                "Deduplicate, prioritise, and group by severity. "
                "Write a 4–6 sentence top-level summary, then list "
                "the top 5–10 issues with file:line references. "
                "Do NOT call any GitHub-mutating tool — the runner will "
                "publish the review deterministically.\n\n"

                "End your message with exactly one of these verdict keywords "
                "on its own final line: "
                "APPROVE / REQUEST_CHANGES / COMMENT.\n"

                "Use REQUEST_CHANGES if any upstream finding was CRITICAL or HIGH; "
                "COMMENT for medium/low only; "
                "APPROVE if there are no issues. "
                + (
                    f"(Installation id for context: {install_id})"
                    if install_id
                    else ""
                )
            ),
            expected_output=(
                "Markdown review body. Final line is exactly one of: "
                "REQUEST_CHANGES | COMMENT | APPROVE."
            ),
            agent=self.senior_synthesizer,
            context=[
                diff_task,
                security_task,
                quality_task,
                coverage_task,
                perf_task,
            ],
        )

        return [
            diff_task,
            security_task,
            quality_task,
            coverage_task,
            perf_task,
            memo_task,
        ]


def _verdict_from_text(text: str | None) -> ReviewVerdict | None:
    """Extract a verdict keyword from the synthesizer's memo.

    When multiple keywords appear (LLM ambiguity), the *most conservative*
    wins: REQUEST_CHANGES > COMMENT > APPROVE.
    This is intentional — a blocking outcome should never be downgraded by an
    ambiguous mention of APPROVE elsewhere in the body.
    """

    if not text:
        return None

    upper = text.upper()

    for keyword in ("REQUEST_CHANGES", "COMMENT", "APPROVE"):
        if keyword in upper:
            return ReviewVerdict(keyword)

    return None


def _task_output(task: Task) -> str | None:
    raw = getattr(task, "output", None)

    if raw is None:
        return None

    for attr in ("raw_output", "raw", "result", "exported_output"):
        val = getattr(raw, attr, None)

        if isinstance(val, str) and val:
            return val

    if isinstance(raw, str):
        return raw

    try:
        return str(raw)

    except Exception:  # noqa: BLE001
        return None