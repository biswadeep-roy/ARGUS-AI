"""Tests for the runner's helper functions (no network)."""

from __future__ import annotations

from argus.schemas.finding import Finding, FindingCategory, Severity
from argus.workers.runner import _inline_comments, _is_reviewable


def test_is_reviewable_python() -> None:
    assert _is_reviewable("src/app/db.py") is True


def test_is_reviewable_js() -> None:
    assert _is_reviewable("web/src/api.js") is True


def test_is_reviewable_lockfile() -> None:
    assert _is_reviewable("requirements.txt") is True
    assert _is_reviewable("package-lock.json") is True


def test_is_not_reviewable_binary() -> None:
    assert _is_reviewable("assets/logo.png") is False
    assert _is_reviewable("data.tar.gz") is False
    assert _is_reviewable("model.bin") is False


def _f(sev: Severity, path: str = "x.py", line: int = 1) -> Finding:
    return Finding(
        file_path=path,
        line_start=line,
        line_end=line,
        severity=sev,
        category=FindingCategory.SECURITY,
        title="t",
        message="m",
        tool="t",
    )


def test_inline_comments_orders_by_severity() -> None:
    findings = [
        _f(Severity.LOW, line=10),
        _f(Severity.CRITICAL, line=20),
        _f(Severity.HIGH, line=30),
    ]
    inline = _inline_comments(findings)
    assert [c.line for c in inline] == [20, 30, 10]


def test_inline_comments_respects_limit() -> None:
    findings = [_f(Severity.LOW, line=i) for i in range(1, 50)]
    inline = _inline_comments(findings, limit=5)
    assert len(inline) == 5


def test_inline_comment_body_contains_severity_and_rule_tags() -> None:
    f = _f(Severity.HIGH).model_copy(update={"rule_id": "rule.x", "tool": "semgrep"})
    inline = _inline_comments([f])
    assert "[HIGH]" in inline[0].body
    assert "rule.x" in inline[0].body
    assert "semgrep" in inline[0].body