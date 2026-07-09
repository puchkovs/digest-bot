"""FastAPI healthcheck app — used by Oracle Cloud / Docker / monitoring."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import FastAPI
from sqlalchemy import func, select

from digest_bot.db import Item, Source, async_session_factory

app = FastAPI(title="digest-bot", version="0.1.0")


@app.get("/health")
async def health() -> dict:
    """Liveness/readiness probe. Returns 200 + DB stats."""
    try:
        async with async_session_factory()() as session:
            sources = (await session.execute(select(func.count(Source.id)))).scalar_one()
            items = (await session.execute(select(func.count(Item.id)))).scalar_one()
        return {
            "status": "ok",
            "ts": datetime.now(UTC).isoformat(),
            "sources": sources,
            "items": items,
        }
    except Exception as exc:
        return {"status": "degraded", "error": str(exc)}


@app.get("/")
async def root() -> dict:
    return {"service": "digest-bot", "docs": "/docs", "health": "/health"}