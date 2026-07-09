"""Tests for the collector layer — mocked HTTP."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
import respx

from digest_bot.collectors import build_collector


@pytest.mark.asyncio
async def test_rss_collector_parses_feed(respx_mock) -> None:
    rss_xml = """<?xml version='1.0' encoding='UTF-8'?>
    <rss version='2.0'><channel>
        <title>Test Feed</title>
        <link>https://example.com</link>
        <description>desc</description>
        <item>
            <title>Hello world</title>
            <link>https://example.com/a</link>
            <guid>https://example.com/a</guid>
            <pubDate>Thu, 09 Jul 2026 12:00:00 +0000</pubDate>
            <description>Short body</description>
        </item>
        <item>
            <title>Second</title>
            <link>https://example.com/b</link>
            <guid>https://example.com/b</guid>
            <pubDate>Thu, 09 Jul 2026 11:00:00 +0000</pubDate>
        </item>
    </channel></rss>
    """
    respx_mock.get("https://example.com/feed").mock(
        return_value=respx.MockResponse(200, text=rss_xml)
    )

    collector = build_collector("rss")
    items = await collector.collect("https://example.com/feed", limit=10)
    await collector.aclose()

    assert len(items) == 2
    assert items[0].title == "Hello world"
    assert items[0].url == "https://example.com/a"
    assert items[0].published_at.tzinfo is not None
    assert items[1].title == "Second"


@pytest.mark.asyncio
async def test_hn_collector_uses_algolia(respx_mock) -> None:
    respx_mock.get("https://hn.algolia.com/api/v1/search_by_date").mock(
        return_value=respx.MockResponse(
            200,
            json={
                "hits": [
                    {
                        "objectID": "1",
                        "title": "Show HN: My project",
                        "url": "https://example.com/proj",
                        "created_at_i": int(datetime.now(UTC).timestamp()),
                    },
                    {
                        "objectID": "2",
                        "title": "Ask HN: Best IDE?",
                        "url": None,
                        "created_at_i": int(datetime.now(UTC).timestamp()),
                    },
                ]
            },
        )
    )

    collector = build_collector("hackernews")
    items = await collector.collect("", limit=10)
    await collector.aclose()

    assert len(items) == 2
    assert items[0].url.startswith("https://")
    assert items[1].url.startswith("https://news.ycombinator.com")  # fallback to HN discuss