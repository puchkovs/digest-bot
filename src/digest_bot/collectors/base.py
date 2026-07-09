"""Collector base classes + registry."""

from __future__ import annotations

import abc
from dataclasses import dataclass
from datetime import UTC, datetime

import feedparser  # type: ignore[import-untyped]
import httpx
from bs4 import BeautifulSoup
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from digest_bot.utils import get_logger

log = get_logger("collectors")


@dataclass(slots=True)
class CollectedItem:
    """A normalised representation of a piece of content.

    ``external_id`` is the unique key within the source (URL for RSS/HN,
    message id for Telegram).
    """

    external_id: str
    title: str
    url: str
    published_at: datetime
    summary_raw: str | None = None


class Collector(abc.ABC):
    """Base class for all collectors.

    Each collector knows how to pull *new* items for one source URL/channel.
    """

    kind: str = "abstract"

    def __init__(self, http_timeout: float = 30.0) -> None:
        self._client = httpx.AsyncClient(
            timeout=http_timeout,
            headers={"User-Agent": "digest-bot/0.1"},
            follow_redirects=True,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    @abc.abstractmethod
    async def collect(self, locator: str, limit: int = 30) -> list[CollectedItem]:
        """Fetch items for the given source. Override in subclasses."""


# ----------------------------------------------------------------------
# Shared helpers
# ----------------------------------------------------------------------
_registry: dict[str, type[Collector]] = {}


def register_collector(kind: str, cls: type[Collector]) -> None:
    _registry[kind] = cls


@retry(
    retry=retry_if_exception_type(httpx.HTTPError),
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=8),
    reraise=True,
)
async def fetch_text(client: httpx.AsyncClient, url: str) -> str:
    r = await client.get(url)
    r.raise_for_status()
    return r.text


def html_to_text(html: str, max_chars: int = 4000) -> str:
    """Strip HTML to plain text, truncated to ``max_chars``."""
    soup = BeautifulSoup(html or "", "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    text = soup.get_text(separator=" ", strip=True)
    text = " ".join(text.split())
    return text[:max_chars]


def parse_entry_datetime(entry) -> datetime | None:
    """Try every date field feedparser exposes, fall back to ``published_parsed``."""
    for attr in ("published_parsed", "updated_parsed", "created_parsed"):
        st = entry.get(attr)
        if st:
            try:
                from datetime import datetime
                from time import mktime
                return datetime.fromtimestamp(mktime(st), tz=UTC)
            except Exception:
                pass
    for attr in ("published", "updated"):
        s = entry.get(attr)
        if s:
            from email.utils import parsedate_to_datetime
            try:
                dt = parsedate_to_datetime(s)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=UTC)
                return dt
            except Exception:
                pass
    return None


def feedparser_parse(url: str, raw: str) -> feedparser.FeedParserDict:
    """Small wrapper so tests can monkeypatch it."""
    return feedparser.parse(raw)