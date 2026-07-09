"""ORM models.

Designed for the simplest possible schema that answers all questions
the bot asks:

* where do items come from  -> ``Source``
* what did we group them by -> ``Category``
* what came in              -> ``Item``
* what did we send          -> ``Delivery``

All tables use ``created_at`` for auditability.
"""

from __future__ import annotations

import enum
from datetime import UTC, datetime

from sqlalchemy import (
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    """Declarative base — keeps the rest of the models clean."""


class SourceKind(enum.StrEnum):
    RSS = "rss"
    TELEGRAM = "telegram"
    HACKERNEWS = "hackernews"


class Source(Base):
    """A place we collect items from."""

    __tablename__ = "sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[SourceKind] = mapped_column(Enum(SourceKind), nullable=False)
    # For RSS/HN: the URL. For Telegram: channel username (e.g. "durov").
    locator: Mapped[str] = mapped_column(String(512), nullable=False)
    title: Mapped[str | None] = mapped_column(String(256))
    # JSON-encoded list of category names attached to this source.
    categories_csv: Mapped[str] = mapped_column(String(256), default="")
    enabled: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=func.now()
    )

    items: Mapped[list[Item]] = relationship(back_populates="source")

    __table_args__ = (
        UniqueConstraint("kind", "locator", name="uq_sources_kind_locator"),
    )

    @property
    def categories(self) -> list[str]:
        return [c.strip() for c in self.categories_csv.split(",") if c.strip()]


class Item(Base):
    """A single piece of content collected from a source."""

    __tablename__ = "items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_id: Mapped[int] = mapped_column(
        ForeignKey("sources.id", ondelete="CASCADE"), index=True
    )
    # URL or message link — globally unique to prevent re-collecting the same story.
    external_id: Mapped[str] = mapped_column(String(512), nullable=False)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    url: Mapped[str] = mapped_column(String(1024), nullable=False)
    summary_raw: Mapped[str | None] = mapped_column(Text)
    published_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    # Cosine similarity to the closest cluster centre — set during dedup.
    embedding: Mapped[str | None] = mapped_column(Text)  # JSON-encoded list[float]
    cluster_id: Mapped[int | None] = mapped_column(Integer, index=True)
    # 0..1 importance score set by the ranker.
    score: Mapped[float | None] = mapped_column(Float)
    delivered: Mapped[bool] = mapped_column(default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=func.now()
    )

    source: Mapped[Source] = relationship(back_populates="items")

    __table_args__ = (
        UniqueConstraint("source_id", "external_id", name="uq_items_source_extid"),
        Index("ix_items_published_unscored", "published_at", "score"),
    )


class Category(Base):
    """A user-defined category (e.g. ``AI``, ``Dev``)."""

    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(String(256))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=func.now()
    )


class Delivery(Base):
    """Audit log for a digest that was actually sent to the user."""

    __tablename__ = "deliveries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sent_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=func.now()
    )
    item_count: Mapped[int] = mapped_column(Integer, default=0)
    telegram_message_id: Mapped[int | None] = mapped_column(Integer)
    body_md: Mapped[str] = mapped_column(Text)