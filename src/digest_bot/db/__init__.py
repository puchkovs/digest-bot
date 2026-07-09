"""Database layer: async SQLAlchemy 2.0 ORM with typed Mapped[] annotations.

The bot is single-tenant and small — SQLite is more than enough for v1.
When migrating to PostgreSQL on the Oracle Cloud VM, only ``DATABASE_URL``
needs to change.
"""

from digest_bot.db.models import (
    Base,
    Category,
    Delivery,
    Item,
    Source,
    SourceKind,
)
from digest_bot.db.session import (
    async_session_factory,
    close_engine,
    get_engine,
    init_db,
)

__all__ = [
    "Base",
    "Category",
    "Delivery",
    "Item",
    "Source",
    "SourceKind",
    "async_session_factory",
    "close_engine",
    "get_engine",
    "init_db",
]