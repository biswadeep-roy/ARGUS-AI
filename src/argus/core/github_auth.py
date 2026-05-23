"""GitHub App authentication helpers."""

from __future__ import annotations

import hashlib
import hmac
import time
from dataclasses import dataclass
from pathlib import Path

import httpx
import jwt as pyjwt
from tenacity import retry, stop_after_attempt, wait_exponential

from argus.core.config import Settings, get_settings
from argus.core.exceptions import (
    ConfigurationError,
    GitHubAPIError,
    WebhookVerificationError,
)
from argus.core.logging import get_logger

logger = get_logger(__name__)


@dataclass(slots=True)
class InstallationToken:
    token: str
    expires_at: int  # epoch seconds
    installation_id: int

    def expires_in(self) -> int:
        return max(0, self.expires_at - int(time.time()))

    def is_expired(self, leeway_seconds: int = 60) -> bool:
        return self.expires_in() <= leeway_seconds


# --------------------------------------------------------------------
# Private key loading
# --------------------------------------------------------------------


def load_private_key(settings: Settings | None = None) -> str:
    """Load the GitHub App PEM private key from env or file."""

    s = settings or get_settings()

    pem_env = s.github_app_private_key.get_secret_value()
    if pem_env:
        # Allow either real newlines or escaped \n in env vars.
        return pem_env.replace("\\n", "\n")

    path = s.github_app_private_key_path
    if not path:
        raise ConfigurationError(
            "No GitHub App private key configured. "
            "Set GITHUB_APP_PRIVATE_KEY or GITHUB_APP_PRIVATE_KEY_PATH."
        )

    p = Path(path)

    if not p.exists():
        raise ConfigurationError(
            f"GitHub App private key file not found: {path}"
        )

    return p.read_text(encoding="utf-8")


# --------------------------------------------------------------------
# Signing / token exchange
# --------------------------------------------------------------------


def create_app_jwt(
    *,
    app_id: str | None = None,
    ttl_seconds: int = 540,
) -> str:
    """
    Sign a short-lived JWT proving we are the App.

    Args:
        app_id: GitHub App ID. Defaults to env.
        ttl_seconds:
            Token lifetime. GitHub allows up to 600s;
            we use 540 so the iat/exp window is safely
            inside their allowed clock skew.
    """

    s = get_settings()

    pem = load_private_key(s)

    aid = app_id or s.github_app_id
    if not aid:
        raise ConfigurationError(
            "GITHUB_APP_ID is required to mint an App JWT."
        )

    now = int(time.time())

    # GitHub recommends backdating iat by 60s
    # to tolerate clock skew.
    payload = {
        "iat": now - 60,
        "exp": now + ttl_seconds,
        "iss": aid,
    }

    return pyjwt.encode(payload, pem, algorithm="RS256")


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(min=1, max=10),
    reraise=True,
)
def get_installation_token(
    installation_id: int,
) -> InstallationToken:
    """
    Exchange the App JWT for an installation-scoped access token.

    Tokens last 1 hour. Callers should cache them per installation
    and refresh on expiry (see InstallationToken.is_expired).
    """

    s = get_settings()

    app_jwt = create_app_jwt()

    url = (
        f"{s.github_api_url.rstrip('/')}"
        f"/app/installations/{installation_id}/access_tokens"
    )

    headers = {
        "Authorization": f"Bearer {app_jwt}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "ArgusAI",
    }

    with httpx.Client(timeout=15.0) as client:
        resp = client.post(url, headers=headers)

    if resp.status_code >= 400:
        logger.warning(
            "github_installation_token_failed",
            status=resp.status_code,
            body=resp.text[:300],
        )

        raise GitHubAPIError(
            f"Installation token exchange failed: {resp.status_code}"
        )

    data = resp.json()

    # GitHub returns expires_at as ISO 8601 (Zulu).
    expires_at_iso: str = data["expires_at"]

    from datetime import datetime

    expires_epoch = int(
        datetime.fromisoformat(
            expires_at_iso.replace("Z", "+00:00")
        ).timestamp()
    )

    return InstallationToken(
        token=data["token"],
        expires_at=expires_epoch,
        installation_id=installation_id,
    )


# --------------------------------------------------------------------
# Webhook signature verification
# --------------------------------------------------------------------


def verify_webhook_signature(
    payload: bytes,
    signature_header: str | None,
) -> None:
    """
    Verify an incoming webhook's `X-Hub-Signature-256` header.

    Raises:
        WebhookVerificationError:
            If the header is missing, malformed,
            or does not match the payload HMAC.
    """

    s = get_settings()

    secret = (
        s.github_webhook_secret
        .get_secret_value()
        .encode("utf-8")
    )

    if not signature_header:
        raise WebhookVerificationError(
            "Missing X-Hub-Signature-256 header"
        )

    if not signature_header.startswith("sha256="):
        raise WebhookVerificationError(
            "Malformed signature header"
        )

    sent = signature_header.removeprefix("sha256=")

    expected = hmac.new(
        secret,
        payload,
        hashlib.sha256,
    ).hexdigest()

    if not hmac.compare_digest(sent, expected):
        raise WebhookVerificationError(
            "Webhook signature mismatch"
        )


# --------------------------------------------------------------------
# Token cache (process-local, thread-safe)
# --------------------------------------------------------------------


class _TokenCache:
    """
    Thread-safe per-installation token cache.

    In a multi-worker deployment each Celery worker
    holds its own cache. That's fine — installation
    tokens are cheap to mint and last an hour.
    """

    def __init__(self) -> None:
        import threading

        self._tokens: dict[int, InstallationToken] = {}
        self._lock = threading.Lock()

    def get(
        self,
        installation_id: int,
    ) -> InstallationToken:
        with self._lock:
            cached = self._tokens.get(installation_id)

            if cached and not cached.is_expired():
                return cached

            fresh = get_installation_token(installation_id)

            self._tokens[installation_id] = fresh

            return fresh

    def clear(self) -> None:
        with self._lock:
            self._tokens.clear()


_token_cache = _TokenCache()


def get_cached_installation_token(
    installation_id: int,
) -> InstallationToken:
    """Cached accessor."""

    return _token_cache.get(installation_id)


def headers_for_installation(
    installation_id: int,
) -> dict[str, str]:
    """Build authenticated headers for an installation."""

    tok = get_cached_installation_token(installation_id)

    return {
        "Authorization": f"token {tok.token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "ArgusAI",
    }


def headers_for_pat(
    token: str | None = None,
) -> dict[str, str]:
    """
    Build headers using a Personal Access Token
    (CLI/standalone fallback).
    """

    s = get_settings()

    pat = token or s.github_pat.get_secret_value()

    if not pat:
        raise ConfigurationError(
            "No GitHub PAT configured (GITHUB_PAT)."
        )

    return {
        "Authorization": f"token {pat}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "ArgusAI",
    }