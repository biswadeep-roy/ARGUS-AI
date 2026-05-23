"""Tests for the pull-request webhook payload schema."""

from __future__ import annotations

from argus.schemas.webhook import PullRequestEvent


def _payload(**overrides):  # type: ignore[no-untyped-def]
    base = {
        "action": "opened",
        "pull_request": {
            "number": 7,
            "state": "open",
            "draft": False,
            "title": "feat: thing",
            "user": {"login": "biswadeep"},
            "head": {"sha": "deadbeefdeadbeef", "ref": "feature/thing"},
            "base": {"sha": "cafebabecafebabe", "ref": "main"},
        },
        "repository": {"full_name": "biswadeep/example", "default_branch": "main"},
        "installation": {"id": 12345},
    }
    base.update(overrides)
    return base


def test_should_review_for_opened_open_non_draft() -> None:
    e = PullRequestEvent.model_validate(_payload())
    assert e.should_review is True


def test_skips_draft_prs() -> None:
    payload = _payload()
    payload["pull_request"]["draft"] = True
    e = PullRequestEvent.model_validate(payload)
    assert e.should_review is False


def test_skips_closed_prs() -> None:
    payload = _payload(action="closed")
    payload["pull_request"]["state"] = "closed"
    e = PullRequestEvent.model_validate(payload)
    assert e.should_review is False


def test_skips_labeled_action() -> None:
    e = PullRequestEvent.model_validate(_payload(action="labeled"))
    assert e.should_review is False