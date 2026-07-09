"""Hacker News collector.

Uses the Algolia HN search API which gives us timestamped, high-quality
stories without needing auth or scraping. Great default source.
"""

from __future__ import annotations

from datetime import UTC, datetime

from digest_bot.collectors.base import CollectedItem, Collector
from digest_bot.utils import get_logger

log = get_logger("collectors.hn")

ALGOLIA_URL = "https://hn.algolia.com/api/v1/search_by_date"


class HackerNewsCollector(Collector):
    kind = "hackernews"

    async def collect(self, locator: str, limit: int = 30) -> list[CollectedItem]:
        # ``locator`` here is treated as a free-text query.
        # Empty locator = top recent stories.
        params = {
            "tags": "story",
            "hitsPerPage": str(min(limit, 50)),
        }
        if locator:
            params["query"] = locator

        r = await self._client.get(ALGOLIA_URL, params=params)
        r.raise_for_status()
        hits = r.json().get("hits", [])

        items: list[CollectedItem] = []
        for h in hits[:limit]:
            url = h.get("url") or h.get("story_text") or ""
            hn_url = f"https://news.ycombinator.com/item?id={h['objectID']}"
            if not url:
                url = hn_url
            title = (h.get("title") or "").strip()
            if not title:
                continue
            ts = h.get("created_at_i")
            published = (
                datetime.fromtimestamp(ts, tz=UTC)
                if ts
                else datetime.now(UTC)
            )
            items.append(
                CollectedItem(
                    external_id=h["objectID"],
                    title=title,
                    url=url,
                    published_at=published,
                    summary_raw=None,
                )
            )

        log.info("hn.collected", locator=locator, count=len(items))
        return items