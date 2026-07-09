"""aiogram 3 bot + handlers.

Single-tenant by design: every handler checks ``is_owner`` first and
silently drops messages from anyone else. That way the token can leak
without giving strangers control.
"""

from __future__ import annotations

import shlex
from typing import Any

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command
from aiogram.types import Message

from digest_bot.config import get_settings
from digest_bot.db import (
    Category,
    Item,
    Source,
    SourceKind,
    async_session_factory,
)
from digest_bot.utils import get_logger

log = get_logger("bot")


# ----------------------------------------------------------------------
# Wiring helpers
# ----------------------------------------------------------------------
def is_owner(message: Message) -> bool:
    """Return True only for the configured Telegram user id."""
    return bool(message.from_user and message.from_user.id == get_settings().telegram_owner_id)


def build_bot() -> Bot:
    settings = get_settings()
    return Bot(
        token=settings.telegram_bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.MARKDOWN),
    )


def build_dispatcher() -> Dispatcher:
    dp = Dispatcher()
    router = Router()
    router.message.filter(F.from_user.is_not(None))
    router.message.middleware(OwnerOnlyMiddleware())
    _register_handlers(router)
    dp.include_router(router)
    return dp


# ----------------------------------------------------------------------
# Middleware
# ----------------------------------------------------------------------
from aiogram import BaseMiddleware  # noqa: E402
from aiogram.types import TelegramObject  # noqa: E402


class OwnerOnlyMiddleware(BaseMiddleware):
    """Drop every event that doesn't come from the configured owner."""

    async def __call__(self, handler, event: TelegramObject, data: dict[str, Any]):  # type: ignore[override]
        if isinstance(event, Message) and not is_owner(event):
            log.warning("bot.unauthorised", user=event.from_user.id if event.from_user else None)
            return  # swallow
        return await handler(event, data)


# ----------------------------------------------------------------------
# Handlers
# ----------------------------------------------------------------------
def _register_handlers(router: Router) -> None:
    router.message(Command("start", "help"))(cmd_start)
    router.message(Command("add"))(cmd_add)
    router.message(Command("remove", "rm"))(cmd_remove)
    router.message(Command("sources", "list"))(cmd_sources)
    router.message(Command("cat", "category"))(cmd_category)
    router.message(Command("cats"))(cmd_cats)
    router.message(Command("time"))(cmd_time)
    router.message(Command("now", "collect"))(cmd_collect_now)
    router.message(Command("digest"))(cmd_digest_now)
    router.message(Command("stats"))(cmd_stats)


async def cmd_start(message: Message) -> None:
    text = (
        "👋 *Привет! Я digest-bot.*\n\n"
        "Каждое утро я присылаю одну сводку из твоих источников.\n\n"
        "*Команды:*\n"
        "• `/add <rss|url|tg|hn> <locator>` — добавить источник\n"
        "• `/remove <id>` — убрать\n"
        "• `/sources` — список\n"
        "• `/cat <name> <source_id…>` — категория для источников\n"
        "• `/cats` — список категорий\n"
        "• `/time HH:MM` — время рассылки\n"
        "• `/collect` — собрать источники сейчас\n"
        "• `/digest` — сгенерить дайджест сейчас\n"
        "• `/stats` — статистика\n"
    )
    await message.answer(text)


async def cmd_add(message: Message) -> None:
    """``/add rss https://habr.com/ru/rss/all``"""
    args = shlex.split(message.text or "")[1:]  # type: ignore[arg-type]
    if len(args) < 2:
        await message.answer("Формат: `/add <rss|hn|tg> <locator>`")
        return
    kind, locator = args[0].lower(), args[1]
    try:
        source_kind = SourceKind(kind)
    except ValueError:
        await message.answer("kind должен быть `rss`, `hn` или `tg`")
        return

    async with async_session_factory()() as session:
        from sqlalchemy import select

        existing = (
            await session.execute(
                select(Source).where(
                    Source.kind == source_kind, Source.locator == locator
                )
            )
        ).scalar_one_or_none()
        if existing:
            await message.answer(f"Уже есть: #{existing.id} {existing.title or existing.locator}")
            return
        title = " ".join(args[2:]) or locator
        session.add(Source(kind=source_kind, locator=locator, title=title))
        await session.commit()
    await message.answer(f"✅ Добавлен источник #{source_kind.value}: {locator}")


async def cmd_remove(message: Message) -> None:
    args = (message.text or "").split()[1:]
    if not args or not args[0].isdigit():
        await message.answer("Формат: `/remove <source_id>`")
        return
    sid = int(args[0])
    async with async_session_factory()() as session:
        src = await session.get(Source, sid)
        if not src:
            await message.answer("Нет такого id")
            return
        await session.delete(src)
        await session.commit()
    await message.answer(f"🗑 Удалён источник #{sid}")


async def cmd_sources(message: Message) -> None:
    async with async_session_factory()() as session:
        from sqlalchemy import select

        rows = (await session.execute(select(Source).order_by(Source.id))).scalars().all()
        if not rows:
            await message.answer("Источников пока нет. `/add rss https://habr.com/ru/rss/all`")
            return
        lines = ["*Источники:*"]
        for s in rows:
            flag = "✅" if s.enabled else "⏸"
            cats = f" · {s.categories_csv}" if s.categories_csv else ""
            lines.append(f"{flag} #{s.id} `{s.kind.value}` {s.title or s.locator}{cats}")
        await message.answer("\n".join(lines))


async def cmd_category(message: Message) -> None:
    args = (message.text or "").split()[1:]
    if len(args) < 2:
        await message.answer("Формат: `/cat <name> <source_id…>`")
        return
    name, *ids = args
    async with async_session_factory()() as session:
        # upsert category
        from sqlalchemy import select

        cat = (
            await session.execute(select(Category).where(Category.name == name))
        ).scalar_one_or_none()
        if cat is None:
            cat = Category(name=name)
            session.add(cat)
            await session.flush()
        for sid in ids:
            if not sid.isdigit():
                continue
            src = await session.get(Source, int(sid))
            if not src:
                continue
            existing = {c.strip() for c in (src.categories_csv or "").split(",") if c.strip()}
            existing.add(name)
            src.categories_csv = ",".join(sorted(existing))
        await session.commit()
    await message.answer(f"🏷 Категория `{name}` проставлена.")


async def cmd_cats(message: Message) -> None:
    async with async_session_factory()() as session:
        from sqlalchemy import select

        rows = (await session.execute(select(Category).order_by(Category.name))).scalars().all()
        if not rows:
            await message.answer("Категорий пока нет.")
            return
        lines = ["*Категории:*"]
        for c in rows:
            lines.append(f"• `{c.name}` — {c.description or '—'}")
        await message.answer("\n".join(lines))


async def cmd_time(message: Message) -> None:
    args = (message.text or "").split()[1:]
    if not args:
        await message.answer(f"Сейчас: `{get_settings().deliver_time}`")
        return
    from digest_bot.config import reload_settings

    new_time = args[0]
    # Validate before writing.
    try:
        hh, mm = new_time.split(":")
        assert 0 <= int(hh) < 24 and 0 <= int(mm) < 60
    except Exception:
        await message.answer("Формат: `/time HH:MM` (24ч)")
        return
    _write_env_value("DIGEST_DELIVER_TIME", new_time)
    reload_settings()
    await message.answer(f"⏰ Время рассылки: `{new_time}`")


def _write_env_value(key: str, value: str) -> None:
    """Persist a single DIGEST_* key in the local .env file."""

    from digest_bot.config import PROJECT_ROOT

    env_path = PROJECT_ROOT / ".env"
    if not env_path.exists():
        env_path.write_text(f"{key}={value}\n", encoding="utf-8")
        return
    lines = env_path.read_text(encoding="utf-8").splitlines()
    found = False
    for i, ln in enumerate(lines):
        if ln.startswith(f"{key}="):
            lines[i] = f"{key}={value}"
            found = True
            break
    if not found:
        lines.append(f"{key}={value}")
    env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


async def cmd_collect_now(message: Message) -> None:
    """Trigger an out-of-band collection pass."""
    await message.answer("⏳ Собираю источники…")
    from digest_bot.llm import make_embeddings
    from digest_bot.pipeline import collect_and_store, embed_and_rank

    inserted = await collect_and_store()
    embedded = await embed_and_rank(make_embeddings(), lookback_hours=get_settings().lookback_hours)
    await message.answer(f"✅ Новых: {inserted}, обработано: {embedded}")


async def cmd_digest_now(message: Message) -> None:
    """Generate + send a digest right now."""
    from digest_bot.llm import make_llm
    from digest_bot.pipeline import build_digest

    s = get_settings()
    await message.answer("⏳ Считаю дайджест…")
    res = await build_digest(
        make_llm(), lookback_hours=s.lookback_hours, max_items=s.max_items
    )
    if res.delivered_count == 0:
        await message.answer(res.markdown)
        return
    # Telegram limit is 4096 chars per message.
    if len(res.markdown) <= 4000:
        await message.answer(res.markdown)
    else:
        head, *chunks = [res.markdown[i : i + 4000] for i in range(0, len(res.markdown), 4000)]
        await message.answer(head)
        for ch in chunks:
            await message.answer(ch)


async def cmd_stats(message: Message) -> None:
    async with async_session_factory()() as session:
        from sqlalchemy import func, select

        items_total = (await session.execute(select(func.count(Item.id)))).scalar_one()
        delivered = (await session.execute(select(func.count(Item.id)).where(Item.delivered.is_(True)))).scalar_one()
        sources_total = (await session.execute(select(func.count(Source.id)))).scalar_one()
        sources_on = (
            await session.execute(
                select(func.count(Source.id)).where(Source.enabled.is_(True))
            )
        ).scalar_one()
    await message.answer(
        f"📊 *Статистика*\n"
        f"• Источников: {sources_on} активных / {sources_total} всего\n"
        f"• Элементов: {delivered} доставлено / {items_total} всего"
    )