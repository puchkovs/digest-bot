"""Entry point: wire bot + scheduler + web + LLM providers together.

Run with::

    python -m digest_bot.main

Or via Docker / systemd (see ``scripts/`` and ``deploy/``).
"""

from __future__ import annotations

import asyncio
import signal
from contextlib import suppress

import uvicorn

from digest_bot.bot import build_bot, build_dispatcher
from digest_bot.config import get_settings
from digest_bot.db import close_engine, ensure_data_dir, init_db
from digest_bot.llm import make_embeddings, make_llm
from digest_bot.pipeline import (
    build_digest,
    collect_and_store,
    embed_and_rank,
)
from digest_bot.scheduler import build_scheduler
from digest_bot.utils import get_logger, setup_logging
from digest_bot.web import app as fastapi_app

log = get_logger("main")


# ----------------------------------------------------------------------
# Job wrappers
# ----------------------------------------------------------------------
async def job_collect() -> None:
    settings = get_settings()
    log.info("job.collect.start")
    try:
        inserted = await collect_and_store()
        await embed_and_rank(make_embeddings(), lookback_hours=settings.lookback_hours)
        log.info("job.collect.done", inserted=inserted)
    except Exception as exc:
        log.error("job.collect.failed", err=str(exc))


async def job_deliver() -> None:
    settings = get_settings()
    log.info("job.deliver.start")
    bot = build_bot()
    try:
        llm = make_llm()
        result = await build_digest(
            llm,
            lookback_hours=settings.lookback_hours,
            max_items=settings.max_items,
        )
        if result.delivered_count == 0:
            log.info("job.deliver.empty")
            return
        head = result.markdown[:4000]
        await bot.send_message(chat_id=settings.telegram_owner_id, text=head)
        for i in range(4000, len(result.markdown), 4000):
            await bot.send_message(
                chat_id=settings.telegram_owner_id,
                text=result.markdown[i : i + 4000],
            )
        log.info("job.deliver.done", count=result.delivered_count)
    except Exception as exc:
        log.error("job.deliver.failed", err=str(exc))
    finally:
        await bot.session.close()


# ----------------------------------------------------------------------
# Main async entrypoint
# ----------------------------------------------------------------------
async def run() -> None:
    settings = get_settings()
    setup_logging(settings.log_level)
    log.info("main.boot", version="0.1.0", tz=settings.timezone)

    ensure_data_dir()
    await init_db()

    # --- scheduler ---
    scheduler = build_scheduler(collect_job=job_collect, digest_job=job_deliver)

    # --- telegram ---
    bot = build_bot()
    dp = build_dispatcher()

    # --- healthcheck web server ---
    config = uvicorn.Config(
        fastapi_app, host="0.0.0.0", port=8000, log_level="warning"
    )
    server = uvicorn.Server(config)

    # --- shutdown coordination ---
    stop_event = asyncio.Event()

    def _stop(*_: object) -> None:
        log.info("main.signal_received")
        stop_event.set()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        with suppress(NotImplementedError):
            loop.add_signal_handler(sig, _stop)

    scheduler.start()
    log.info("main.scheduler_started")

    web_task = asyncio.create_task(server.serve(), name="web")
    polling_task = asyncio.create_task(
        dp.start_polling(bot, handle_signals=False), name="bot"
    )
    log.info("main.ready")

    try:
        await stop_event.wait()
    finally:
        log.info("main.shutdown.begin")
        scheduler.shutdown(wait=False)
        with suppress(Exception):
            await dp.stop_polling()
        await bot.session.close()
        server.should_exit = True
        await asyncio.gather(web_task, polling_task, return_exceptions=True)
        await close_engine()
        log.info("main.shutdown.done")


def main() -> None:
    asyncio.run(run())


if __name__ == "__main__":
    main()