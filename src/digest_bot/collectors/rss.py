"""RSS / Atom feed collector."""

from __future__ import annotations

from datetime import UTC, datetime

from digest_bot.collectors.base import (
    CollectedItem,
    Collector,
    feedparser_parse,
    fetch_text,
    html_to_text,
    parse_entry_datetime,
)
from digest_bot.utils import get_logger

log = get_logger("collectors.rss")


class RSSCollector(Collector):
    kind = "rss"

    async def collect(self, locator: str, limit: int = 30) -> list[CollectedItem]:
        raw = await fetch_text(self._client, locator)
        feed = feedparser_parse(locator, raw)

        items: list[CollectedItem] = []
        for entry in feed.entries[:limit]:
            url = entry.get("link") or entry.get("id") or ""
            if not url:
                continue
            title = (entry.get("title") or "").strip()
            if not title:
                continue
            external_id = entry.get("id") or entry.get("guid") or url
            published = parse_entry_datetime(entry) or datetime.now(UTC)
            summary = html_to_text(entry.get("summary") or entry.get("description") or "")
            items.append(
                CollectedItem(
                    external_id=external_id,
                    title=title,
                    url=url,
                    published_at=published,
                    summary_raw=summary or None,
                )
            )

        log.info("rss.collected", locator=locator, count=len(items))
        return items