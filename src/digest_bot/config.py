"""Centralised configuration via pydantic-settings.

All values come from environment variables (or a local `.env` file).
Single source of truth — no ``os.getenv`` scattered around the code.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Application settings.

    All fields are populated from environment variables prefixed with ``DIGEST_``.
    """

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        env_prefix="DIGEST_",
        case_sensitive=False,
        extra="ignore",
    )

    # ------------------------------------------------------------------
    # Telegram
    # ------------------------------------------------------------------
    telegram_bot_token: str = Field(..., min_length=10)
    telegram_owner_id: int = Field(..., description="Numeric Telegram user id of the single owner.")

    # ------------------------------------------------------------------
    # LLM
    # ------------------------------------------------------------------
    llm_provider: Literal["ollama", "minimax", "mock"] = "ollama"
    llm_model: str = "qwen2.5:7b"
    llm_base_url: str = "http://localhost:11434"
    llm_temperature: float = 0.2
    llm_max_tokens: int = 1024

    # MiniMax (private, used when llm_provider == "minimax")
    minimax_api_key: str | None = None
    minimax_base_url: str | None = None

    # ------------------------------------------------------------------
    # Embeddings (for deduplication)
    # ------------------------------------------------------------------
    embed_provider: Literal["ollama", "minimax", "mock"] = "ollama"
    embed_model: str = "nomic-embed-text"
    embed_base_url: str = "http://localhost:11434"
    dedup_threshold: float = 0.88

    # ------------------------------------------------------------------
    # Database
    # ------------------------------------------------------------------
    db_url: str = f"sqlite:///{PROJECT_ROOT / 'data' / 'digest.db'}"

    # ------------------------------------------------------------------
    # Scheduler
    # ------------------------------------------------------------------
    collect_cron: str = "0 * * * *"  # hourly
    deliver_time: str = "09:00"  # daily HH:MM
    lookback_hours: int = 24
    max_items: int = 15
    per_source_limit: int = 30

    # ------------------------------------------------------------------
    # Misc
    # ------------------------------------------------------------------
    log_level: str = "INFO"
    timezone: str = "Europe/Moscow"
    user_agent: str = (
        "digest-bot/0.1 (+https://github.com/oxso1teee/digest-bot)"
    )

    # ------------------------------------------------------------------
    # Validators
    # ------------------------------------------------------------------
    @field_validator("deliver_time")
    @classmethod
    def _validate_deliver_time(cls, value: str) -> str:
        """Make sure ``HH:MM`` parses."""
        try:
            hh, mm = value.split(":")
            assert 0 <= int(hh) < 24
            assert 0 <= int(mm) < 60
        except Exception as exc:
            raise ValueError(
                f"deliver_time must be HH:MM (24h), got {value!r}"
            ) from exc
        return value

    @field_validator("dedup_threshold")
    @classmethod
    def _validate_dedup(cls, value: float) -> float:
        if not 0.0 <= value <= 1.0:
            raise ValueError("dedup_threshold must be between 0 and 1")
        return value

    @field_validator("timezone")
    @classmethod
    def _validate_tz(cls, value: str) -> str:
        # Avoid ZoneInfo import at import-time: cheap string check first.
        if not value or "/" not in value:
            raise ValueError(
                "timezone must look like a tz database name, e.g. Europe/Moscow"
            )
        return value


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()  # type: ignore[call-arg]


def reload_settings() -> Settings:
    """Clear the cache so the next call re-reads the .env file."""
    get_settings.cache_clear()
    return get_settings()