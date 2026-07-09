"""End-to-end smoke test against the real local Ollama.

Run from the project root with the venv active::

    PYTHONPATH=src python scripts/demo.py

Populates the DB with a couple of RSS feeds + HN, runs collect -> embed ->
rank -> summarise -> digest, and prints the resulting Markdown.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

# ensure project root is importable
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


async def main() -> None:  # noqa: PLR0915
    from digest_bot.config import get_settings
    from digest_bot.db import (
        Item,
        Source,
        SourceKind,
        async_session_factory,
        init_db,
    )
    from digest_bot.db.session import ensure_data_dir
    from digest_bot.llm import OllamaEmbeddings, OllamaLLM
    from digest_bot.pipeline import build_digest, collect_and_store, embed_and_rank

    # Point at a fresh demo DB so we don't pollute user state.
    demo_db = ROOT / "data" / "demo.db"
    demo_db.parent.mkdir(parents=True, exist_ok=True)
    if demo_db.exists():
        demo_db.unlink()

    import os

    os.environ["DIGEST_DB_URL"] = f"sqlite:///{demo_db}"
    os.environ["DIGEST_LLM_PROVIDER"] = "ollama"
    os.environ["DIGEST_EMBED_PROVIDER"] = "ollama"
    # bot is not running in demo mode — provide stubs so Settings validates
    os.environ.setdefault("DIGEST_TELEGRAM_BOT_TOKEN", "demo-not-a-real-token")
    os.environ.setdefault("DIGEST_TELEGRAM_OWNER_ID", "1")

    from digest_bot.config import reload_settings

    reload_settings()
    ensure_data_dir()
    await init_db()

    # Pre-populate sources so we don't depend on the bot.
    async with async_session_factory()() as session:
        sources = [
            Source(
                kind=SourceKind.RSS,
                locator="https://habr.com/ru/rss/all/",
                title="Habr",
                categories_csv="Dev",
            ),
            Source(
                kind=SourceKind.HACKERNEWS,
                locator="",
                title="Hacker News",
                categories_csv="AI / ML",
            ),
            Source(
                kind=SourceKind.RSS,
                locator="https://www.opennet.ru/opennews/opennews_all.rss",
                title="OpenNet",
                categories_csv="Dev",
            ),
        ]
        session.add_all(sources)
        await session.commit()

    print("\n>>> collecting items…")
    inserted = await collect_and_store()
    print(f">>> inserted: {inserted}")

    print("\n>>> embedding + ranking (this calls Ollama)…")
    embedder = OllamaEmbeddings(get_settings().embed_base_url, get_settings().embed_model)
    n = await embed_and_rank(embedder, lookback_hours=get_settings().lookback_hours)
    await embedder.aclose()
    print(f">>> processed: {n}")

    print("\n>>> building digest (this calls Ollama LLM per item)…")
    llm = OllamaLLM(get_settings().llm_base_url, get_settings().llm_model)
    result = await build_digest(
        llm,
        lookback_hours=get_settings().lookback_hours,
        max_items=get_settings().max_items,
    )
    await llm.aclose()

    print("\n" + "=" * 60)
    print(result.markdown)
    print("=" * 60)
    print(f"\n>>> delivered_count: {result.delivered_count}")

    # show that "delivered" really flipped
    async with async_session_factory()() as session:
        from sqlalchemy import func, select

        delivered = (
            await session.execute(select(func.count(Item.id)).where(Item.delivered.is_(True)))
        ).scalar_one()
    print(f">>> delivered items in DB: {delivered}")


if __name__ == "__main__":
    asyncio.run(main())