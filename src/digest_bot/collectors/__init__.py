"""Source collectors — fetch raw items from feeds."""

from digest_bot.collectors.base import (
    CollectedItem,
    Collector,
    register_collector,
)
from digest_bot.collectors.hackernews import HackerNewsCollector
from digest_bot.collectors.rss import RSSCollector

# Register built-ins on import.
register_collector("rss", RSSCollector)
register_collector("hackernews", HackerNewsCollector)


def build_collector(kind: str) -> Collector:
    """Construct a collector by kind name. Used by the scheduler."""
    from digest_bot.collectors.base import _registry  # local import: avoid cycles

    if kind not in _registry:
        raise KeyError(f"Unknown collector kind: {kind}")
    return _registry[kind]()


__all__ = [
    "CollectedItem",
    "Collector",
    "HackerNewsCollector",
    "RSSCollector",
    "build_collector",
]