"""Async SQLAlchemy engine + session factory + init helpers."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from digest_bot.db.models import Base
from digest_bot.utils import get_logger

log = get_logger("db")


def _to_async_url(url: str) -> str:
    """Translate ``sqlite:///./x.db`` -> ``sqlite+aiosqlite:///./x.db``.

    We deliberately keep this dumb — only the ``sqlite`` driver is auto-mapped.
    Any other backend (e.g. ``postgresql+asyncpg://…``) must already be in
    async form in the env var.
    """
    if url.startswith("sqlite:///") and "+aiosqlite" not in url:
        return "sqlite+aiosqlite:///" + url[len("sqlite:///") :]
    return url


_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def get_engine() -> AsyncEngine:
    """Lazily build the global AsyncEngine."""
    global _engine, _session_factory
    if _engine is None:
        from digest_bot.config import get_settings  # late import: avoids cycle

        settings = get_settings()
        url = _to_async_url(settings.db_url)
        # SQLite needs this for multi-threaded aiogram + APScheduler.
        connect_args: dict = {}
        if url.startswith("sqlite"):
            connect_args["check_same_thread"] = False
        _engine = create_async_engine(url, echo=False, connect_args=connect_args)
        _session_factory = async_sessionmaker(
            _engine, expire_on_commit=False, class_=AsyncSession
        )
        log.info("db.engine_ready", url=url)
    return _engine


def async_session_factory() -> async_sessionmaker[AsyncSession]:
    """Return the cached factory, initialising the engine on demand."""
    if _session_factory is None:
        get_engine()
    assert _session_factory is not None
    return _session_factory


async def init_db() -> None:
    """Create tables and the data/ directory if missing.

    For v1 we use ``Base.metadata.create_all`` — Alembic is wired up for later.
    """
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    log.info("db.schema_ready")


@asynccontextmanager
async def session_scope() -> AsyncIterator[AsyncSession]:
    """Yield an ``AsyncSession`` that commits on success, rolls back on error."""
    factory = async_session_factory()
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def close_engine() -> None:
    """Dispose the engine (used on shutdown)."""
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
        log.info("db.engine_closed")
    _engine = None
    _session_factory = None


def ensure_data_dir() -> None:
    """Create the directory holding the SQLite file (SQLAlchemy won't)."""
    from digest_bot.config import get_settings

    settings = get_settings()
    if settings.db_url.startswith("sqlite"):
        path = Path(settings.db_url.split("///", 1)[1])
        path.parent.mkdir(parents=True, exist_ok=True)