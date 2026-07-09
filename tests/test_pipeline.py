"""Tests for the dedup / rank logic in the pipeline."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from digest_bot.db import Item, Source, SourceKind, async_session_factory, init_db
from digest_bot.llm import MockEmbeddings
from digest_bot.pipeline import embed_and_rank


@pytest.mark.asyncio
async def test_embed_and_rank_groups_duplicates() -> None:
    await init_db()
    now = datetime.now(UTC)
    async with async_session_factory()() as session:
        src = Source(kind=SourceKind.RSS, locator="https://example.com/feed", title="ex")
        session.add(src)
        await session.flush()
        # Three items, two of them semantically identical (sharing keywords),
        # one off-topic. MockEmbeddings uses a bag-of-words hash, so identical
        # keywords produce identical vectors and merge into one cluster.
        texts = [
            "openai released model",
            "openai released model",
            "pizza recipe today",
        ]
        for i, t in enumerate(texts):
            session.add(
                Item(
                    source_id=src.id,
                    external_id=f"item-{i}",
                    title=t,
                    url=f"https://example.com/{i}",
                    published_at=now - timedelta(minutes=10),
                )
            )
        await session.commit()

    embedder = MockEmbeddings()
    processed = await embed_and_rank(embedder, lookback_hours=2)
    assert processed == 3

    async with async_session_factory()() as session:
        from sqlalchemy import select

        rows = (await session.execute(select(Item))).scalars().all()
    cluster_ids = sorted(r.cluster_id for r in rows)
    assert cluster_ids.count(cluster_ids[0]) == 2  # two items merged
    scores = [r.score for r in rows]
    assert all(s is not None and s > 0 for s in scores)
    # the cluster with two items gets a tiny bonus
    dup_score = next(r.score for r in rows if r.title.startswith("openai"))
    lone_score = next(r.score for r in rows if r.title.startswith("pizza"))
    assert dup_score > lone_score