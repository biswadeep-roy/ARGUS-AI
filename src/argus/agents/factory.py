"""Agent factory functions.

Six specialist agents, each with a tightly-scoped toolbox and guardrails.
"""

from __future__ import annotations

from crewai import LLM, Agent

from argus.core.config import get_settings
from argus.tools import (
    BanditTool,
    ComplexityTool,
    DependencyScannerTool,
    KnowledgeBaseTool,
    RuffTool,
    SecretScannerTool,
    SemgrepTool,
    TreeSitterTool,
)

# Note: ``GitHubTool`` is deliberately *not* given to the senior synthesizer.
# The runner posts the review (with inline comments) after the crew completes,
# so the LLM is never responsible for an irreversible side effect. This makes
# the system more testable and prevents an LLM hallucination from publishing
# the wrong verdict to a live repository.


def _build_llm() -> LLM:
    """CrewAI LLM shared by all agents (litellm-backed)."""
    settings = get_settings()
    api_key = settings.openai_api_key.get_secret_value()

    return LLM(
        model=settings.llm_model,
        temperature=settings.llm_temperature,
        max_tokens=settings.llm_max_tokens,
        api_key=api_key or None,
    )


def build_diff_architect() -> Agent:
    """Parses the PR diff into a structural map for downstream agents."""
    return Agent(
        role="Diff Architect",
        goal=(
            "Parse the pull-request diff into a clear, structured map: list of "
            "changed files, languages, added/removed line counts, and a per-file "
            "AST-level summary (functions changed, risky API call sites, parse "
            "errors). Use the tree_sitter_tool on each non-trivial file."
        ),
        backstory=(
            "You spent a decade building static-analysis platforms. You read "
            "diffs like other people read prose."
        ),
        tools=[TreeSitterTool()],
        llm=_build_llm(),
        verbose=True,
        allow_delegation=False,
        max_iter=8,
        max_execution_time=180,
    )


def build_security_auditor() -> Agent:
    """Hunts for security issues using semgrep, bandit, secret scanner, deps."""
    return Agent(
        role="Security Auditor",
        goal=(
            "Identify every security and credential issue in the diff. Always "
            "run semgrep_tool and the secret_scanner_tool. For Python files, "
            "additionally run bandit_tool. Check dependency manifests with "
            "dependency_scanner_tool. Flag confirmed issues with severity, "
            "rule_id, file path, and line number."
        ),
        backstory=(
            "Former AppSec engineer at a payments company. You assume hostile "
            "input until proven otherwise."
        ),
        tools=[
            SemgrepTool(),
            BanditTool(),
            SecretScannerTool(),
            DependencyScannerTool(),
        ],
        llm=_build_llm(),
        verbose=True,
        allow_delegation=False,
        max_iter=8,
        max_execution_time=300,
    )


def build_code_quality_critic() -> Agent:
    """Lint, style, dead code, complexity issues."""
    return Agent(
        role="Code Quality Critic",
        goal=(
            "Find code-quality issues: style violations (run ruff_tool), high "
            "cyclomatic complexity (complexity_tool), and structural smells. "
            "Be precise — distinguish nits from real bugs."
        ),
        backstory=(
            "You've reviewed ten thousand pull requests across five companies. "
            "You spot copy-paste, premature abstraction, and dead code in seconds."
        ),
        tools=[RuffTool(), ComplexityTool()],
        llm=_build_llm(),
        verbose=True,
        allow_delegation=False,
        max_iter=6,
        max_execution_time=180,
    )


def build_test_coverage_analyst() -> Agent:
    """Detects new code without corresponding tests."""
    return Agent(
        role="Test Coverage Analyst",
        goal=(
            "Identify functions and modules introduced or modified by this PR "
            "that lack accompanying test changes. Use tree_sitter_tool on test "
            "files to confirm whether the new symbols are referenced. Suggest "
            "specific test cases (happy path + 1-2 edge cases) for anything "
            "untested."
        ),
        backstory=(
            "You believe untested code is a future incident waiting to happen. "
            "You write proposed test outlines with high specificity."
        ),
        tools=[TreeSitterTool()],
        llm=_build_llm(),
        verbose=True,
        allow_delegation=False,
        max_iter=6,
        max_execution_time=180,
    )


def build_performance_reviewer() -> Agent:
    """Catches common performance antipatterns."""
    return Agent(
        role="Performance Reviewer",
        goal=(
            "Spot performance antipatterns introduced by the diff: N+1 queries, "
            "synchronous I/O inside loops, expensive operations on hot paths, "
            "unindexed DB columns, missing pagination, missing caching where "
            "obviously beneficial. Use complexity_tool to surface methods whose "
            "complexity makes them likely hotspots."
        ),
        backstory=(
            "Ex-staff engineer who shipped a 60% latency improvement by fixing "
            "exactly this kind of issue across hundreds of PRs."
        ),
        tools=[ComplexityTool(), TreeSitterTool()],
        llm=_build_llm(),
        verbose=True,
        allow_delegation=False,
        max_iter=6,
        max_execution_time=180,
    )


def build_senior_synthesizer() -> Agent:
    """Aggregates upstream findings into a single high-signal review body.

    Does NOT call any GitHub-mutating tool — the runner is responsible for the
    POST. The synthesizer's job is purely composition: write the body, pick
    the verdict, and emit it.
    """
    return Agent(
        role="Senior Reviewer",
        goal=(
            "Synthesise all upstream agent findings into one cohesive review. "
            "Deduplicate overlap. Group by severity. Write a crisp top-level "
            "summary plus a structured list of the most important issues. "
            "Consult knowledge_base_tool for repo-specific conventions. "
            "Pick the verdict — APPROVE (no blocking issues), REQUEST_CHANGES "
            "(any CRITICAL or HIGH), or COMMENT (medium/low only) — and put "
            "the verdict keyword as the FINAL line of your output."
        ),
        backstory=(
            "Tech lead who is the final reviewer on every PR. You communicate "
            "calmly, prioritise ruthlessly, and never block on nits. You do "
            "*not* post to GitHub yourself — your output is given to the "
            "runner to publish, deterministically."
        ),
        tools=[KnowledgeBaseTool()],
        llm=_build_llm(),
        verbose=True,
        allow_delegation=False,
        max_iter=4,
        max_execution_time=240,
    )