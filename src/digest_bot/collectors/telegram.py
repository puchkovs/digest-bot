"""Telegram channel collector (optional).

Uses Telethon to *read* public channels without admin rights — the bot
account only needs a normal user ``api_id`` / ``api_hash`` from
https://my.telegram.org.

This collector is NOT registered automatically — to enable it you must
import it once and call ``register_collector("telegram", TelegramCollector)``.
That way the bot works fine on a fresh machine without Telethon credentials.
"""

from __future__ import annotations

import os
from datetime import UTC
from pathlib import Path

from digest_bot.collectors.base import CollectedItem, Collector
from digest_bot.utils import get_logger

log = get_logger("collectors.telegram")


class TelegramCollector(Collector):
    kind = "telegram"

    def __init__(self, session_path: str | None = None) -> None:
        # We deliberately skip the base httpx init — telethon has its own loop.
        self.session_path = session_path or os.environ.get(
            "DIGEST_TELETHON_SESSION", "./data/telethon.session"
        )

    async def aclose(self) -> None:
        """Telethon client is closed in :meth:`_ensure_client`."""
        if getattr(self, "_client", None) is not None:
            await self._client.disconnect()
            self._client = None

    async def _ensure_client(self) -> None:
        """Lazily build a Telethon client."""
        if getattr(self, "_client", None) is not None:
            return
        try:
            from telethon import TelegramClient  # type: ignore
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "Telethon is not installed. Run: pip install telethon"
            ) from exc

        api_id = int(os.environ.get("DIGEST_TELEGRAM_API_ID", "0"))
        api_hash = os.environ.get("DIGEST_TELEGRAM_API_HASH", "")
        if not api_id or not api_hash:
            raise RuntimeError(
                "DIGEST_TELEGRAM_API_ID and DIGEST_TELEGRAM_API_HASH must be set"
            )

        Path(self.session_path).parent.mkdir(parents=True, exist_ok=True)
        self._client = TelegramClient(self.session_path, api_id, api_hash)
        await self._client.start()

    async def collect(self, locator: str, limit: int = 30) -> list[CollectedItem]:
        """``locator`` here is a channel username like ``durov`` or ``t.me/durov``."""
        await self._ensure_client()

        channel = locator.strip()
        if channel.startswith("https://t.me/"):
            channel = channel.removeprefix("https://t.me/")
        if channel.startswith("t.me/"):
            channel = channel.removeprefix("t.me/")
        channel = channel.strip("/")

        entity = await self._client.get_entity(channel)
        items: list[CollectedItem] = []
        async for msg in self._client.iter_messages(entity, limit=limit):
            if not msg.text or not msg.date:
                continue
            text = msg.text.strip()
            first_line = text.split("\n", 1)[0][:200]
            url = (
                f"https://t.me/{channel}/{msg.id}"
                if getattr(entity, "username", None)
                else f"tg://privatepost?channel={entity.id}&post={msg.id}"
            )
            items.append(
                CollectedItem(
                    external_id=str(msg.id),
                    title=first_line or "(no title)",
                    url=url,
                    published_at=msg.date.replace(tzinfo=UTC),
                    summary_raw=text[:4000] or None,
                )
            )

        log.info("telegram.collected", locator=channel, count=len(items))
        return items