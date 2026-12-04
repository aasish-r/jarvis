import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base

#: What the owner chose at a pause: went back to work, opened the app anyway,
#: or answered "What pulled you here?" (free text or a shortcut).
PAUSE_OUTCOMES = ("back", "skip", "answered")


class FocusPause(Base):
    """One pause: a tracked app or site opened while a focus block was running (#557).

    A pause is recorded whatever the owner chose, so "Back to work" can be counted.
    It hangs off the paired device that showed it (``ON DELETE CASCADE``), which is
    how the wellbeing wipe removes pauses without wellbeing importing mental: the
    wipe deletes devices through ``app.core.purge.delete_with_dependents``.

    ``theme`` is the label of the "why" theme the answer joined, in the owner's own
    phrasing; themes are not a table, they are the distinct labels on these rows.
    ``reason`` is an optional coaching ``Reason`` value (``unclear``, ``too-hard``,
    ``capacity`` …) stored as plain text, because mental never imports coaching.
    """

    __tablename__ = "mental_focus_pauses"
    __table_args__ = (
        Index("ix_mental_focus_pauses_user_occurred", "user_id", "occurred_at"),
        Index("ix_mental_focus_pauses_user_theme", "user_id", "theme"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    device_id: Mapped[str] = mapped_column(
        ForeignKey("wellbeing_devices.id", ondelete="CASCADE"), nullable=False
    )
    #: When the pause was shown (UTC, naive like every stored instant).
    occurred_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    #: ``android`` (an app, by package) or ``web`` (a site, by domain).
    platform: Mapped[str] = mapped_column(String(16), nullable=False)
    app_package: Mapped[str | None] = mapped_column(String(255), nullable=True)
    domain: Mapped[str | None] = mapped_column(String(255), nullable=True)
    #: The focus block (planned window or focus session) the pause interrupted.
    time_block_id: Mapped[str | None] = mapped_column(
        ForeignKey("time_blocks.id", ondelete="SET NULL"), nullable=True
    )
    #: One of ``PAUSE_OUTCOMES``.
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)
    #: What the owner wrote (or the shortcut's label when they tapped one).
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: The "why" theme this answer joined, in the owner's own words.
    theme: Mapped[str | None] = mapped_column(String(120), nullable=True)
    #: Optional closed coaching reason value; plain text (mental never imports coaching).
    reason: Mapped[str | None] = mapped_column(String(32), nullable=True)
    #: The reply Jarvis showed on the pause: a short headline line and one sentence.
    reply_headline: Mapped[str | None] = mapped_column(Text, nullable=True)
    reply_body: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
