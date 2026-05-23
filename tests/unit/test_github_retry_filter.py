"""Verify that the GitHubClient retry policy treats 4xx as terminal.

We test the helper that converts response -> exception type. Network plumbing
is not exercised here – that lives in integration tests with respx.
"""

from __future__ import annotations

import httpx
import pytest

from argus.core.exceptions import GitHubAPIError
from argus.tools.github_tool import _RetryableGitHubError, _raise_for_status


def _response(status_code: int, body: str = "") -> httpx.Response:
    return httpx.Response(status_code=status_code, text=body)


def test_2xx_passes() -> None:
    _raise_for_status("GET", "/x", _response(200))
    _raise_for_status("GET", "/x", _response(299))


def test_4xx_raises_terminal() -> None:
    with pytest.raises(GitHubAPIError) as exc:
        _raise_for_status("GET", "/x", _response(404))
    # Terminal – NOT the retryable subclass.
    assert not isinstance(exc.value, _RetryableGitHubError)


def test_401_raises_terminal() -> None:
    with pytest.raises(GitHubAPIError) as exc:
        _raise_for_status("GET", "/x", _response(401))
    assert not isinstance(exc.value, _RetryableGitHubError)


def test_429_is_retryable() -> None:
    with pytest.raises(_RetryableGitHubError):
        _raise_for_status("GET", "/x", _response(429))


def test_5xx_is_retryable() -> None:
    with pytest.raises(_RetryableGitHubError):
        _raise_for_status("GET", "/x", _response(503))