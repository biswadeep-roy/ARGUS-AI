"""Tests for the conservative verdict-precedence rule.

If the LLM's memo contains multiple verdict keywords, the most conservative
one wins: REQUEST_CHANGES > COMMENT > APPROVE.
"""

from __future__ import annotations

from argus.crews.review_crew import _verdict_from_text
from argus.schemas.review import ReviewVerdict


def test_none_when_text_is_empty() -> None:
    assert _verdict_from_text("") is None
    assert _verdict_from_text(None) is None


def test_request_changes_beats_others() -> None:
    text = "I suggest you APPROVE in some cases but actually REQUEST_CHANGES here."
    assert _verdict_from_text(text) == ReviewVerdict.REQUEST_CHANGES


def test_comment_beats_approve() -> None:
    """Critical: if the LLM mentions both APPROVE and COMMENT, COMMENT wins."""
    text = "Mostly fine - APPROVE works here, but let me leave a COMMENT first."
    assert _verdict_from_text(text) == ReviewVerdict.COMMENT


def test_lone_approve() -> None:
    assert _verdict_from_text("Looks great. APPROVE.") == ReviewVerdict.APPROVE


def test_case_insensitive() -> None:
    assert _verdict_from_text("...verdict: approve.") == ReviewVerdict.APPROVE
    assert _verdict_from_text("Final: request_changes") == ReviewVerdict.REQUEST_CHANGES