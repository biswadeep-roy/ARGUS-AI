"""Tests for webhook robustness – malformed JSON and unrecognised payloads.

The webhook handler must:
 * 401 on missing/bad signature (already tested in test_github_auth.py)
 * 400 on JSON parse failure after a valid signature
 * 200/ignored on a validly signed but unrecognised payload shape
"""

from __future__ import annotations

import hashlib
import hmac

import pytest
from httpx import ASGITransport, AsyncClient

pytestmark = pytest.mark.asyncio


def _sign(body: bytes, secret: bytes) -> str:
    return "sha256=" + hmac.new(secret, body, hashlib.sha256).hexdigest()


async def test_malformed_json_after_valid_signature_returns_400() -> None:
    from argus.api.main import app

    transport = ASGITransport(app=app)
    secret = b"test-webhook-secret"
    body = b"not-valid-json"
    sig = _sign(body, secret)
    
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.post(
            "/webhooks/github",
            content=body,
            headers={
                "X-Hub-Signature-256": sig,
                "X-GitHub-Event": "pull_request",
                "X-GitHub-Delivery": "test",
                "Content-Type": "application/json",
            },
        )
        
    assert r.status_code == 400


async def test_unrecognised_payload_shape_is_accepted_and_ignored() -> None:
    from argus.api.main import app

    transport = ASGITransport(app=app)
    secret = b"test-webhook-secret"
    body = b'{"action":"some_future_event","unknown":"shape"}'
    sig = _sign(body, secret)
    
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.post(
            "/webhooks/github",
            content=body,
            headers={
                "X-Hub-Signature-256": sig,
                "X-GitHub-Event": "pull_request",
                "X-GitHub-Delivery": "test",
                "Content-Type": "application/json",
            },
        )
        
    assert r.status_code == 200
    assert r.json().get("action_taken") == "ignored"