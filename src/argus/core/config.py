"""Application configuration using pydantic-settings."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Strongly-typed application configuration."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ---- App ----
    app_name: str = "ArgusAI"
    app_env: Literal["development", "staging", "production", "test"] = "development"
    app_debug: bool = True
    app_log_level: str = "INFO"
    app_host: str = "0.0.0.0"
    app_port: int = 8000

    # ---- Security ----
    secret_key: SecretStr = SecretStr(
        "change-me-to-a-long-random-string-at-least-32-chars"
    )
    access_token_expire_minutes: int = 60
    algorithm: str = "HS256"
    allowed_origins: str = "http://localhost:8501,http://localhost:3000"

    # ---- LLM ----
    openai_api_key: SecretStr = SecretStr("")
    llm_model: str = "gpt-4o-mini"
    llm_temperature: float = 0.2
    llm_max_tokens: int = 4096

    # ---- GitHub App ----
    github_app_id: str = ""
    github_app_private_key_path: str = ""
    github_app_private_key: SecretStr = SecretStr("")
    github_webhook_secret: SecretStr = SecretStr("change-me")
    github_api_url: str = "https://api.github.com"

    # ---- Personal token fallback ----
    github_pat: SecretStr = SecretStr("")

    # ---- Database ----
    database_url: str = (
        "postgresql+asyncpg://argus:argus@localhost:5432/argus"
    )
    sync_database_url: str = (
        "postgresql+psycopg2://argus:argus@localhost:5432/argus"
    )

    # ---- Redis / Celery ----
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"

    # ---- Vector store ----
    chroma_persist_dir: str = "./data/chroma"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"

    # ---- Static analysis toggles ----
    semgrep_config: str = "auto"
    enable_semgrep: bool = True
    enable_bandit: bool = True
    enable_ruff: bool = True
    enable_secret_scanner: bool = True

    # ---- Observability ----
    otel_exporter_otlp_endpoint: str = ""
    otel_service_name: str = "argus-api"
    prometheus_metrics_path: str = "/metrics"

    @field_validator("app_log_level")
    @classmethod
    def _validate_log_level(cls, v: str) -> str:
        valid = {"CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"}
        v_upper = v.upper()

        if v_upper not in valid:
            raise ValueError(f"app_log_level must be one of {valid}")

        return v_upper

    @property
    def allowed_origins_list(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()


def validate_runtime_config(settings: Settings) -> None:
    """Validate runtime invariants at startup."""
    from argus.core.exceptions import ConfigurationError
    from argus.core.logging import get_logger

    log = get_logger(__name__)

    secret = settings.secret_key.get_secret_value()
    weak_secret = (
        not secret
        or len(secret) < 32
        or secret.startswith("change-me")
    )

    llm_missing = not settings.openai_api_key.get_secret_value()

    webhook_weak = (
        settings.github_webhook_secret.get_secret_value()
        in ("", "change-me")
    )

    if settings.is_production:
        if weak_secret:
            raise ConfigurationError(
                "SECRET_KEY is missing, too short, or the default."
            )

        if llm_missing:
            raise ConfigurationError(
                "OPENAI_API_KEY must be set in production."
            )

        if webhook_weak:
            raise ConfigurationError(
                "GITHUB_WEBHOOK_SECRET must be set in production."
            )

    else:
        if weak_secret:
            log.warning(
                "config_weak_secret_key",
                env=settings.app_env,
            )

        if llm_missing:
            log.warning(
                "config_missing_openai_key",
                env=settings.app_env,
            )

        if webhook_weak:
            log.warning(
                "config_weak_webhook_secret",
                env=settings.app_env,
            )