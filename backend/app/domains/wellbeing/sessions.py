"""Public session-pairing seam for digital-attention events.

Other domains (currently ``mental.reality_overlay``) read attention sessions
through this module, never through ``rollups``' private arithmetic helpers. The
seam owns the two halves of the pairing rule:

- :func:`group_sessions` is the one open/close state machine — which event opens
  a session, which events close it, and how an unterminated tail and a fresh
  open mid-session split the stream.
- :func:`session_seconds` wraps ``rollups.iter_paired_sessions``, the one home
  of the grace fallback and the ``MAX_SESSION_SECONDS`` clamp, so a caller can
  never draw a session longer than the rollup counts.

:func:`source_label` is the one raw label vocabulary (lower-cased domain or
package, no display mapping). Canonical display labels are a separate concern:
wellbeing's read models add :func:`app.core.cross_domain_reads.source_label` on
top, while the reality overlay deliberately keeps the raw label.
"""

from __future__ import annotations

from datetime import datetime

from app.domains.wellbeing.models import WellbeingEvent
from app.domains.wellbeing.rollups import (
    ANDROID_BLUR_EVENT,
    ANDROID_FOCUS_EVENT,
    TERMINATOR_EVENTS,
    ensure_utc,
    iter_paired_sessions,
)

__all__ = [
    "ensure_utc",
    "group_sessions",
    "session_seconds",
    "source_label",
]


def source_label(event: WellbeingEvent) -> str | None:
    """Return the raw lower-cased source label for ``event``, or ``None``.

    A domain wins over an app package, and events naming neither have no
    source. This is the one raw vocabulary, shared by the wellbeing service and
    the reality overlay; it is not a display label.
    """
    if event.domain:
        return event.domain.lower()
    if event.app_package:
        return event.app_package.lower()
    return None


def group_sessions(events: list[WellbeingEvent]) -> list[list[WellbeingEvent]]:
    """Split one sorted source stream into open-to-terminator sessions.

    ``events`` must be sorted by ``occurred_at`` ascending and scoped to one
    (device, source) stream. Each returned session starts with its open event
    (``tab_focused`` or ``app_focused``). Events before the first open are
    ignored. A new open while a session is still open appends the unfinished
    session and starts a fresh one; a terminator (web
    ``tab_blurred``/``idle_30s``/``tab_closed`` or Android ``app_blurred``)
    closes it. A trailing unterminated session is kept.

    This is the one open/close grouping rule; the wellbeing service and the
    reality overlay both call it instead of keeping their own copies.
    """
    sessions: list[list[WellbeingEvent]] = []
    current: list[WellbeingEvent] = []
    for event in events:
        if event.event_type in {"tab_focused", ANDROID_FOCUS_EVENT}:
            if current:
                sessions.append(current)
            current = [event]
            continue
        if current:
            current.append(event)
            if event.event_type in TERMINATOR_EVENTS or event.event_type == ANDROID_BLUR_EVENT:
                sessions.append(current)
                current = []
    if current:
        sessions.append(current)
    return sessions


def session_seconds(
    session: list[WellbeingEvent],
    end: datetime,
    platform: str | None = None,
) -> int:
    """Active seconds of one grouped session, bounded by the caller's ``end``.

    Wraps ``rollups.iter_paired_sessions`` so the grace fallback and the
    ``MAX_SESSION_SECONDS`` clamp apply exactly as they do in the rollup. ``end``
    is the caller's hard bound (a planner block end or a day end); the fallback
    never extends past it. ``platform`` is inferred from the session's open
    event when omitted — ``app_focused`` is Android, everything else is web
    (the rule the reality overlay used before this seam).
    """
    if platform is None:
        platform = "android" if session and session[0].event_type == ANDROID_FOCUS_EVENT else "web"
    return sum(window.seconds for window in iter_paired_sessions(session, end, platform=platform))
