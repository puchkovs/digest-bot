"""Structured logging setup.

Uses ``structlog`` so every log line carries the same JSON-friendly shape and
we get consistent rendering across local dev and production (where systemd
will write to a log file).
"""

from __future__ import annotations

import logging
import sys
from typing import Any

import structlog


def setup_logging(level: str = "INFO") -> None:
    """Configure structlog + stdlib logging in one shot."""

    log_level = getattr(logging, level.upper(), logging.INFO)

    # Stdlib logging — most 3rd-party libs (httpx, sqlalchemy, aiogram) write here.
    logging.basicConfig(
        level=log_level,
        format="%(message)s",
        stream=sys.stdout,
        force=True,
    )

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=False),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.dev.ConsoleRenderer(colors=False),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(log_level),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str | None = None, **initial: Any) -> structlog.stdlib.BoundLogger:
    """Return a bound structlog logger."""
    logger = structlog.get_logger(name) if name else structlog.get_logger()
    if initial:
        logger = logger.bind(**initial)
    return logger  # type: ignore[return-value]