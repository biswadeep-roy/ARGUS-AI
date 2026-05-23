"""Shared pytest fixtures."""

from __future__ import annotations

import os

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
os.environ.setdefault("SYNC_DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("SECRET_KEY", "test-secret-key-must-be-long-enough-1234567890")
os.environ.setdefault("GITHUB_WEBHOOK_SECRET", "test-webhook-secret")
os.environ.setdefault("OPENAI_API_KEY", "sk-test-not-real")

import pytest


@pytest.fixture(scope="session")
def anyio_backend() -> str:
    return "asyncio"