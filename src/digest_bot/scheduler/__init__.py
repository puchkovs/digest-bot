"""APScheduler wiring."""

from __future__ import annotations

from collections.abc import Callable

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from digest_bot.config import get_settings
from digest_bot.utils import get_logger

log = get_logger("scheduler")


def build_scheduler(
    *,
    collect_job: Callable,
    digest_job: Callable,
) -> AsyncIOScheduler:
    s = get_settings()
    sched = AsyncIOScheduler(timezone=s.timezone)

    sched.add_job(
        collect_job,
        CronTrigger.from_crontab(s.collect_cron, timezone=s.timezone),
        id="collect",
        name="collect sources",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=600,
    )

    hh, mm = s.deliver_time.split(":")
    sched.add_job(
        digest_job,
        CronTrigger(hour=int(hh), minute=int(mm), timezone=s.timezone),
        id="digest",
        name="deliver daily digest",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=1800,
    )

    log.info(
        "scheduler.built",
        collect=s.collect_cron,
        deliver=s.deliver_time,
        tz=s.timezone,
    )
    return sched