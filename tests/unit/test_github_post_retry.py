"""Verify POST is more conservative about retries than GET.

A 5xx response on a POST that creates a review could mean the review WAS
actually created and the response just failed in transit. Retrying would
double-post. So POST only retries on 429 (definitely not created) and
network errors (definitely not delivered). GET retries on both.

This test checks the structural contract – different exception types are
retried by the two policies – rather than invoking tenacity end-to-end,
which would require monkey-patching httpx clients.
"""

from __future__ import annotations

import httpx

from argus.tools.github_tool import (
    _GET_RETRY,
    _POST_RETRY,
    _RateLimitedGitHubError,
    _RetryableGitHubError,
    _raise_for_status,
)


def _retried_exceptions(policy: dict) -> tuple:  # type: ignore[type-arg]
    """Extract the exception tuple a tenacity policy retries on."""
    # The policy's "retry" entry is a tenacity.retry_if_exception_type
    # wrapping a tuple of exception classes; we access the wrapped tuple.
    retry_obj = policy["retry"]
    # The attribute name is `exception_types` on tenacity >= 8.0.
    return retry_obj.exception_types


def test_get_retries_5xx_and_429_and_network() -> None:
    exc_types = _retried_exceptions(_GET_RETRY)
    assert _RetryableGitHubError in exc_types
    assert httpx.HTTPError in exc_types


def test_post_does_not_retry_5xx() -> None:
    exc_types = _retried_exceptions(_POST_RETRY)
    # _RetryableGitHubError (5xx) is NOT in POST's retry set.
    assert _RetryableGitHubError not in exc_types
    # But the narrower _RateLimitedGitHubError (429) IS – it's a subclass
    # of _RetryableGitHubError, so we check by name explicitly.
    assert _RateLimitedGitHubError in exc_types
    # Network errors retry on both methods.
    assert httpx.HTTPError in exc_types


def test_raise_for_status_distinguishes_429_from_500() -> None:
    """The classifier raises the right exception subclass per status code."""
    import pytest

    with pytest.raises(_RateLimitedGitHubError):
        _raise_for_status("POST", "/x", httpx.Response(429))

    # Plain Retryable (not Rate-limited) for 5xx.
    try:
        _raise_for_status("POST", "/x", httpx.Response(503))
    except _RetryableGitHubError as exc:
        assert not isinstance(exc, _RateLimitedGitHubError)
    else:
        raise AssertionError("503 should have raised")