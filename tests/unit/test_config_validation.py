"""Runtime config validation tests."""

from __future__ import annotations

import pytest
from pydantic import SecretStr

from argus.core.config import Settings, validate_runtime_config
from argus.core.exceptions import ConfigurationError


def _settings(**overrides) -> Settings:  # type: ignore[no-untyped-def]
    return Settings(**overrides)


def test_dev_with_weak_secret_does_not_raise() -> None:
    s = _settings(app_env="development", secret_key=SecretStr("change-me-now"))
    validate_runtime_config(s)


def test_prod_with_weak_secret_raises() -> None:
    s = _settings(
        app_env="production",
        secret_key=SecretStr("change-me-to-a-long-random-string-at-least-32-chars"),
        openai_api_key=SecretStr("sk-real"),
        github_webhook_secret=SecretStr("real-secret"),
    )
    with pytest.raises(ConfigurationError):
        validate_runtime_config(s)


def test_prod_with_missing_llm_raises() -> None:
    s = _settings(
        app_env="production",
        secret_key=SecretStr("a" * 64),
        openai_api_key=SecretStr(""),
        github_webhook_secret=SecretStr("real-secret"),
    )
    with pytest.raises(ConfigurationError):
        validate_runtime_config(s)


def test_prod_with_weak_webhook_raises() -> None:
    s = _settings(
        app_env="production",
        secret_key=SecretStr("a" * 64),
        openai_api_key=SecretStr("sk-real"),
        github_webhook_secret=SecretStr("change-me"),
    )
    with pytest.raises(ConfigurationError):
        validate_runtime_config(s)


def test_prod_with_good_config_passes() -> None:
    s = _settings(
        app_env="production",
        secret_key=SecretStr("b" * 64),
        openai_api_key=SecretStr("sk-real"),
        github_webhook_secret=SecretStr("strong-webhook-secret"),
    )
    validate_runtime_config(s)