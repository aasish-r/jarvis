"""The focus pause on the server (#557): context, recording and themes.

Contract only (T1). T3 implements these behind the shapes in ``schemas.py``;
until then the device-token routes answer 501.

- ``pause_context``: is a focus block running for the device's owner (its planned
  window or an in-progress focus session), today's remaining windows, this week's
  change text (read from coaching's contract row with a plain DB read, never by
  importing coaching), up to 3 shortcut theme labels, and the tracked items with
  whether each pauses (``pause_enabled`` and not category ``professional``).
- ``record_pause``: write one ``FocusPause`` for every outcome; for an answer,
  compose the reply and pick the theme. A failed or slow model leaves no reply but
  the record is still written.
- ``theme_summary``: themes with counts and an example quote, and pause counts,
  for the Focus page's "why" card.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.mental.schemas import (
    FocusWhy,
    PauseContextResponse,
    PauseRequest,
    PauseResponse,
)
from app.domains.wellbeing.models import WellbeingDevice


async def pause_context(db: AsyncSession, device: WellbeingDevice) -> PauseContextResponse:
    """What the device needs to decide, offline, whether to pause."""
    raise NotImplementedError("pause context lands in #557 T3")


async def record_pause(
    db: AsyncSession, device: WellbeingDevice, request: PauseRequest
) -> PauseResponse:
    """Record the owner's choice at a pause and return the reply and theme."""
    raise NotImplementedError("pause recording lands in #557 T3")


async def theme_summary(db: AsyncSession, user_id: str, start: date, end: date) -> FocusWhy:
    """The "why" themes and pause counts for the local days ``start``..``end``."""
    raise NotImplementedError("pause themes land in #557 T3")
