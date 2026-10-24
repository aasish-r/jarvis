"""Delivery instrumentation for coaching signals (#183).

The follow-up loop is measured, not asserted: a check-back is *sent* when it is
staged, *opened* when the bell seeds the conversation, *answered* when the
overdue task is resolved, *changed* when that answer moves or drops it, and
*ignored* when the user dismisses the bell item. One append-only row per event
keeps that history readable without parsing the conversation or inferring it
from a ``Suggestion``'s current status (a row is overwritten as it is resolved,
so it cannot answer "how often did this get ignored").

This sits beside ``models.py`` rather than inside it so the delivery slice adds
no edit to the signal-state module. ``ref_type``/``ref_id`` use the
empty-string sentinel the signal state uses, so a ref-less signal still has a
stable identity on both SQLite and Postgres.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Index, String, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.core.effects import EffectResource, write_effect
from app.core.models import OwnedBase

#: The closed event vocabulary. ``changed`` accompanies ``answered`` when the
#: terminal status is ``moved`` or ``dropped`` — the answer that changed the plan.
DELIVERY_EVENTS: tuple[str, ...] = (
    "sent",
    "opened",
    "answered",
    "changed",
    "ignored",
    "skipped",
)


class CoachingDeliveryEvent(OwnedBase):
    """One delivery fact about one signal: who, which signal, what happened."""

    __tablename__ = "coaching_delivery_events"
    __table_args__ = (
        Index("ix_coaching_delivery_events_user_kind_created", "user_id", "kind", "created_at"),
    )

    kind: Mapped[str] = mapped_column(String(64), nullable=False)
    ref_type: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    ref_id: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    event: Mapped[str] = mapped_column(String(16), nullable=False)


async def record_delivery_event(
    db: AsyncSession,
    user_id: str,
    *,
    kind: str,
    event: str,
    ref_type: str = "",
    ref_id: str = "",
) -> CoachingDeliveryEvent:
    """Append one delivery event and declare the coaching effect.

    Append-only on purpose: the row is the metric, so nothing is updated or
    deduped here. An unknown event is a programming error, not user input.
    """
    if event not in DELIVERY_EVENTS:
        raise ValueError(f"Unknown coaching delivery event: {event!r}")
    row = CoachingDeliveryEvent(
        user_id=user_id,
        kind=kind,
        ref_type=ref_type,
        ref_id=ref_id,
        event=event,
    )
    db.add(row)
    await db.flush()
    write_effect(EffectResource.coaching)
    return row


async def has_delivery_event(
    db: AsyncSession,
    user_id: str,
    *,
    kind: str,
    event: str,
    ref_type: str = "",
    ref_id: str = "",
    since: datetime | None = None,
) -> bool:
    """True when this signal ref already has this delivery fact.

    The history is the idempotency key for user-initiated writes: the seed
    route records one ``opened`` per staged check-back and asks this before
    appending anything. ``since`` scopes the question to one raise, because the
    row's ``created_at`` is the raise's identity: an ``opened`` from an older
    raise of the same task must not silence the new one. This helper never
    writes; the append-only metric stays append-only.

    The ``since`` comparison happens in Python rather than SQL: SQLite's
    ``CURRENT_TIMESTAMP`` server default stores whole seconds while a bound
    ``datetime`` is rendered with ``.000000``, so a lexicographic column
    comparison would treat the same instant as older than itself. The newest
    matching row is enough to answer "was it opened at/after this raise".
    """
    stmt = (
        select(CoachingDeliveryEvent.created_at)
        .where(
            CoachingDeliveryEvent.user_id == user_id,
            CoachingDeliveryEvent.kind == kind,
            CoachingDeliveryEvent.event == event,
            CoachingDeliveryEvent.ref_type == ref_type,
            CoachingDeliveryEvent.ref_id == ref_id,
        )
        .order_by(CoachingDeliveryEvent.created_at.desc())
        .limit(1)
    )
    latest = (await db.execute(stmt)).scalar_one_or_none()
    if latest is None:
        return False
    return since is None or latest >= since


__all__ = [
    "DELIVERY_EVENTS",
    "CoachingDeliveryEvent",
    "has_delivery_event",
    "record_delivery_event",
]
