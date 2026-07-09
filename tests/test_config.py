"""Config validation tests."""

from __future__ import annotations

import pytest

from digest_bot.config import get_settings


def test_settings_load() -> None:
    s = get_settings()
    assert s.telegram_bot_token.startswith("test-")
    assert s.telegram_owner_id == 12345
    assert s.llm_provider == "mock"


def test_deliver_time_validates_format() -> None:
    s = get_settings()
    s.deliver_time = "25:00"
    with pytest.raises(ValueError):
        # rebuild via model_validate to run validators
        from pydantic import ValidationError

        from digest_bot.config import Settings

        try:
            Settings.model_validate(s.model_dump())
        except ValidationError as e:  # pragma: no cover - re-raise as pytest
            raise e


def test_dedup_threshold_bounds() -> None:
    s = get_settings()
    s.dedup_threshold = 1.5
    from pydantic import ValidationError

    from digest_bot.config import Settings

    with pytest.raises(ValidationError):
        Settings.model_validate(s.model_dump())