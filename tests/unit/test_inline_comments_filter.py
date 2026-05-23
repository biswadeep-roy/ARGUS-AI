"""Tests for the new inline-comment filter that drops non-diff lines.

GitHub returns 422 if you post an inline comment on a line that is not
part of the PR diff. The runner filters findings via the changed-line set
before posting; this test pins the behaviour.
"""

from __future__ import annotations

from argus.schemas.finding import Finding, FindingCategory, Severity
from argus.workers.runner import _inline_comments


def _f(path: str, line: int, sev: Severity = Severity.HIGH) -> Finding:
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


def test_filters_to_allowed_lines() -> None:
    findings = [
        _f("a.py", 10),   # in diff
        _f("a.py", 999),  # not in diff - pre-existing
        _f("b.py", 1),    # in diff
    ]
    allowed = {("a.py", 10), ("b.py", 1)}
    inline = _inline_comments(findings, allowed_lines=allowed)
    paths_and_lines = {(c.path, c.line) for c in inline}
    assert paths_and_lines == {("a.py", 10), ("b.py", 1)}


def test_no_filter_when_allowed_lines_is_none() -> None:
    findings = [_f("a.py", 10), _f("a.py", 999)]
    inline = _inline_comments(findings, allowed_lines=None)
    assert len(inline) == 2


def test_empty_allowed_set_filters_everything() -> None:
    findings = [_f("a.py", 10)]
    inline = _inline_comments(findings, allowed_lines=set())
    assert inline == []