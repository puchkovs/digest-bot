"""Digest pipeline: collect -> dedup -> rank -> summarise -> format.

This module orchestrates everything. It is deliberately framework-free —
no FastAPI, no aiogram — so it can be exercised by tests and invoked both
by the scheduler and by the ``/digest`` command.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update

from digest_bot.collectors import build_collector
from digest_bot.config import get_settings
from digest_bot.db import (
    Item,
    Source,
    async_session_factory,
)
from digest_bot.llm import (
    EmbeddingProvider,
    LLMProvider,
    cosine_similarity,
    encode_embedding,
)
from digest_bot.utils import get_logger

log = get_logger("pipeline")


# ----------------------------------------------------------------------
# Result types
# ----------------------------------------------------------------------
@dataclass(slots=True)
class RankedItem:
    item_id: int
    title: str
    url: str
    source_title: str | None
    score: float
    cluster_size: int
    summary: str | None


@dataclass(slots=True)
class DigestResult:
    markdown: str
    delivered_count: int


# ----------------------------------------------------------------------
# Prompts — kept tiny so a local 7B model handles them well.
# ----------------------------------------------------------------------
SUMMARISE_SYSTEM = (
    "Ты редактор персональной новостной ленты. "
    "Строго соблюдай правила:\n"
    "1. Пиши ТОЛЬКО на русском языке. Никакого английского, китайского или смеси языков.\n"
    "2. Одна фраза, до 25 слов, без воды и рекламных клише.\n"
    "3. Начинай с существительного, не с фраз 'это', 'новость о том что', 'статья про'.\n"
    "4. Без кавычек и эмодзи."
)
SUMMARISE_USER = (
    "Заголовок: {title}\n"
    "Источник: {source}\n"
    "Описание (может быть пустым): {raw}\n\n"
    "Напиши ОДНО предложение на русском (до 25 слов), объясняющее "
    "почему эта новость важна читателю, который интересуется темой: {topic}. "
    "Только русский язык."
)


def _item_to_input(item: Item, source: Source | None, topic: str) -> tuple[str, str]:
    raw = (item.summary_raw or "")[:1200]
    return (
        SUMMARISE_USER.format(
            title=item.title,
            source=source.title if source and source.title else "unknown",
            raw=raw,
            topic=topic or "технологии и продуктивность",
        ),
        SUMMARISE_SYSTEM,
    )


# ----------------------------------------------------------------------
# Stage 1 — collect & persist
# ----------------------------------------------------------------------
async def collect_and_store() -> int:
    """Run every enabled collector once and persist new items.

    Returns the number of *new* items written to the DB.
    """
    settings = get_settings()
    inserted = 0

    async with async_session_factory()() as session:
        sources = (await session.execute(select(Source).where(Source.enabled.is_(True)))).scalars().all()
        if not sources:
            log.warning("pipeline.no_sources")
            return 0

        for src in sources:
            try:
                collector = build_collector(src.kind.value)
                collected = await collector.collect(src.locator, settings.per_source_limit)
            except Exception as exc:
                log.error("pipeline.collect_failed", source=src.id, locator=src.locator, err=str(exc))
                continue
            finally:
                if "collector" in locals():
                    await collector.aclose()

            for it in collected:
                exists_q = await session.execute(
                    select(Item).where(
                        Item.source_id == src.id, Item.external_id == it.external_id
                    )
                )
                if exists_q.scalar_one_or_none() is not None:
                    continue
                session.add(
                    Item(
                        source_id=src.id,
                        external_id=it.external_id,
                        title=it.title[:500],
                        url=it.url,
                        summary_raw=it.summary_raw,
                        published_at=it.published_at,
                    )
                )
                inserted += 1
        await session.commit()

    log.info("pipeline.collect_done", inserted=inserted)
    return inserted


# ----------------------------------------------------------------------
# Stage 2 — embed + dedup + rank
# ----------------------------------------------------------------------
def _as_utc(dt: datetime) -> datetime:
    """Normalise any datetime to a UTC-aware datetime."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


async def embed_and_rank(
    embedder: EmbeddingProvider,
    *,
    lookback_hours: int,
) -> int:
    """Embed fresh items, group duplicates, score the rest."""
    settings = get_settings()
    cutoff = datetime.now(UTC) - timedelta(hours=lookback_hours)

    async with async_session_factory()() as session:
        items = (
            await session.execute(
                select(Item).where(Item.published_at >= cutoff, Item.embedding.is_(None))
            )
        ).scalars().all()
        if not items:
            log.info("pipeline.embed_nothing_to_do")
            return 0

        texts = [(it.title + "\n" + (it.summary_raw or ""))[:1500] for it in items]
        try:
            vectors = await embedder.embed(texts)
        except Exception as exc:
            log.error("pipeline.embed_failed", err=str(exc))
            return 0

        for it, vec in zip(items, vectors, strict=True):
            it.embedding = encode_embedding(vec)

        # ----- Cluster: greedy agglomerative with cosine threshold -----
        clusters: list[list[int]] = []  # each is [item_id, ...]
        centroids: list[list[float]] = []
        for it, vec in zip(items, vectors, strict=True):
            best = -1.0
            best_idx = -1
            for idx, centroid in enumerate(centroids):
                sim = cosine_similarity(vec, centroid)
                if sim > best:
                    best = sim
                    best_idx = idx
            if best >= settings.dedup_threshold and best_idx >= 0:
                clusters[best_idx].append(it.id)
                # running mean centroid
                old = centroids[best_idx]
                k = len(clusters[best_idx])
                centroids[best_idx] = [
                    (o * (k - 1) + v) / k for o, v in zip(old, vec, strict=True)
                ]
                it.cluster_id = best_idx
            else:
                clusters.append([it.id])
                centroids.append(vec)
                it.cluster_id = len(clusters) - 1

        # ----- Rank: cluster centroid + a small freshness boost -----
        for it, _vec in zip(items, vectors, strict=True):
            cid = it.cluster_id or 0
            cluster_size = len(clusters[cid])
            age_h = (datetime.now(UTC) - _as_utc(it.published_at)).total_seconds() / 3600.0
            freshness = max(0.0, 1.0 - age_h / max(lookback_hours, 1))
            # log-scaled cluster size so a story mentioned 5 times doesn't drown everything.
            size_bonus = 0.1 * (cluster_size - 1)
            it.score = round(freshness + size_bonus, 4)

        await session.commit()
        log.info("pipeline.embed_done", items=len(items), clusters=len(clusters))
        return len(items)


# ----------------------------------------------------------------------
# Stage 3 — build the digest for delivery
# ----------------------------------------------------------------------
async def build_digest(
    llm: LLMProvider,
    *,
    lookback_hours: int,
    max_items: int,
    topic: str = "технологии и продуктивность",
) -> DigestResult:
    """Pick the top ``max_items``, summarise, format as Markdown."""
    cutoff = datetime.now(UTC) - timedelta(hours=lookback_hours)

    async with async_session_factory()() as session:
        # SQLite drops tzinfo on round-trip — fetch a small superset and filter in Python.
        rows = (
            await session.execute(
                select(Item)
                .where(Item.delivered.is_(False))
                .order_by(Item.score.desc().nullslast())
                .limit(max_items * 4)
            )
        ).scalars().all()
        candidates: list[Item] = [r for r in rows if _as_utc(r.published_at) >= cutoff][:max_items]

        # Load the source in one query.
        source_ids = {it.source_id for it in candidates}
        sources: dict[int, Source] = {}
        if source_ids:
            rows = (
                await session.execute(select(Source).where(Source.id.in_(source_ids)))
            ).scalars().all()
            sources = {s.id: s for s in rows}

        ranked: list[RankedItem] = []
        for it in candidates:
            src = sources.get(it.source_id)
            summary = await _summarise_one(llm, it, src, topic)
            ranked.append(
                RankedItem(
                    item_id=it.id,
                    title=it.title,
                    url=it.url,
                    source_title=src.title if src else None,
                    score=it.score or 0.0,
                    cluster_size=1,
                    summary=summary,
                )
            )

        if not ranked:
            md = "_За выбранный период ничего нового не нашлось._"
            return DigestResult(markdown=md, delivered_count=0)

        # Group by source category if defined, otherwise single bucket.
        by_category: dict[str, list[RankedItem]] = {}
        for ri, item in zip(ranked, candidates, strict=True):
            src = sources.get(item.source_id)
            cats = src.categories if src else []
            bucket = cats[0] if cats else "Главное"
            by_category.setdefault(bucket, []).append(ri)

        # ---- format ----
        today = datetime.now(UTC).astimezone().strftime("%d.%m.%Y")
        lines: list[str] = [f"📬 *Дайджест за {today}*", ""]
        for cat, items in by_category.items():
            lines.append(f"*{cat}*")
            for ri in items:
                title = ri.title.replace("*", "").replace("_", "")
                link = ri.url
                src = f" — _{ri.source_title}_" if ri.source_title else ""
                summary = ri.summary or ""
                lines.append(f"• [{title}]({link}){src}")
                if summary:
                    lines.append(f"  {summary}")
            lines.append("")

        lines.append(f"_Собрано из {len(source_ids)} источников · {len(ranked)} тем_")

        markdown = "\n".join(lines)

        # mark delivered
        ids = [it.id for it in candidates]
        if ids:
            await session.execute(
                update(Item).where(Item.id.in_(ids)).values(delivered=True)
            )
            await session.commit()

        return DigestResult(markdown=markdown, delivered_count=len(ids))


async def _summarise_one(llm: LLMProvider, item: Item, source: Source | None, topic: str) -> str:
    user, system = _item_to_input(item, source, topic)
    try:
        resp = await llm.complete(
            user,
            system=system,
            temperature=0.2,
            max_tokens=80,
        )
        text = resp.text.strip().split("\n", 1)[0]
        return text[:400]
    except Exception as exc:
        log.warning("pipeline.summarise_failed", item=item.id, err=str(exc))
        return ""