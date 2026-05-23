"""Schema validation tests."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from argus.schemas.finding import Finding, FindingCategory, Severity
from argus.schemas.review import ReviewRequest


def test_finding_is_blocking_for_high_and_critical() -> None:
    f = Finding(
        file_path="x.py",
        line_start=1,
        line_end=1,
        severity=Severity.HIGH,
        category=FindingCategory.SECURITY,
        title="Test",
        message="msg",
        tool="test",
    )
    assert f.is_blocking is True

    f2 = f.model_copy(update={"severity": Severity.LOW})
    assert f2.is_blocking is False


def test_review_request_validates() -> None:
    r = ReviewRequest(
        repo_full_name="owner/repo",
        pr_number=1,
        head_sha="abcdef1",
        base_sha="0123456",
    )
    assert r.installation_id is None


def test_review_request_rejects_short_sha() -> None:
    with pytest.raises(ValidationError):
        ReviewRequest(
            repo_full_name="owner/repo",
            pr_number=1,
            head_sha="ab",
            base_sha="cd",
        )