"""Shared pytest fixtures."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

# Ensure the bot reads from a clean, temp DB before importing the app.
_tmpdir = tempfile.mkdtemp(prefix="digest-bot-test-")
os.environ["DIGEST_TELEGRAM_BOT_TOKEN"] = "test-token-1234567890"
os.environ["DIGEST_TELEGRAM_OWNER_ID"] = "12345"
os.environ["DIGEST_DB_URL"] = f"sqlite:///{_tmpdir}/test.db"
os.environ["DIGEST_LLM_PROVIDER"] = "mock"
os.environ["DIGEST_EMBED_PROVIDER"] = "mock"
os.environ["DIGEST_LOG_LEVEL"] = "WARNING"


@pytest.fixture(autouse=True)
def _reset_settings_cache():
    """Each test sees a fresh Settings instance."""
    from digest_bot.config import reload_settings

    reload_settings()
    yield
    reload_settings()


@pytest.fixture
def tmp_data_dir():
    """Per-test writable directory."""
    d = Path(tempfile.mkdtemp(prefix="digest-bot-fixture-"))
    yield d
    # Cleanup is automatic — tempfile dir gets removed by OS eventually.


@pytest.fixture
async def db_initialised():
    """Initialise the in-memory SQLite schema."""
    from digest_bot.db import init_db

    await init_db()
    yield
    from digest_bot.db import close_engine

    await close_engine()