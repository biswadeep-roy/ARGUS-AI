"""Unit tests for GitHub App auth helpers."""

from __future__ import annotations

import hashlib
import hmac

import pytest

from argus.core.exceptions import WebhookVerificationError
from argus.core.github_auth import verify_webhook_signature


def _sign(body: bytes, secret: bytes) -> str:
    return "sha256=" + hmac.new(secret, body, hashlib.sha256).hexdigest()


def test_verify_accepts_matching_signature(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    secret = b"test-webhook-secret"
    body = b'{"hello":"world"}'
    sig = _sign(body, secret)
    # Conftest sets GITHUB_WEBHOOK_SECRET to "test-webhook-secret".
    verify_webhook_signature(body, sig)


def test_verify_rejects_missing_header() -> None:
    with pytest.raises(WebhookVerificationError):
        verify_webhook_signature(b"x", None)


def test_verify_rejects_malformed_prefix() -> None:
    with pytest.raises(WebhookVerificationError):
        verify_webhook_signature(b"x", "sha1=deadbeef")


def test_verify_rejects_wrong_signature() -> None:
    with pytest.raises(WebhookVerificationError):
        verify_webhook_signature(b"hello", "sha256=" + "a" * 64)