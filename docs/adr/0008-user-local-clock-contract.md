# Freeze the user-local clock contract

`backend/app/core/time.py` is the single seam for the user's clock: `today`, `now`, `day_bounds`, and `week_bounds` are its public entries, and `CapabilityContext` gains a `today: date` so capabilities read the user's local date from context instead of re-querying the database. We chose this because server-local `date.today()` and UTC `datetime.now(UTC).date()` are not the user's day, and letting each caller solve the clock independently made the boundary silent and untestable; resolving it once also keeps a unit of work internally consistent if it crosses local midnight. Revisit only if a capability needs a clock finer than the turn's date, in which case it calls `now`.

## Amendment: `user_tz` is public, and trust populates `today`

The seam has a fifth public entry, `user_tz`, alongside `today`, `now`, `day_bounds`, and `week_bounds`. Callers that convert between a local wall-clock and a UTC instant (task and planner scheduling, Telegram inbound, and the planner capabilities) need the zone itself, not just the day, so `_user_tz` is exported rather than duplicated or faked away. Read the zone through `user_tz`; never re-derive it.

`CapabilityContext.today` is a required field, populated once per capability execution by the trust seam (`app.ai.trust.run_capability`), which every execution path funnels through — the assistant turn, direct invocation, approval of a staged action, and undo. Capabilities read `context.today` and must never call `Date.today()`/`date.today()`; `user_tz` remains available when a capability genuinely needs the zone.

## Amendment: `to_local` is the read-side conversion entry

The seam has a sixth public entry, `to_local(dt, tz)`: the one place that turns a stored UTC instant into the user's local wall clock. Reads that ask "which local hour, weekday or date is this?" — time-of-day bucketing, weekday patterns, per-hour rollups, calendar-day grouping — convert through it and then read the field, rather than calling `astimezone` ad hoc at each call site. Stored timestamps are UTC and the dialect returns them timezone-less, so a naive value is treated as UTC; `to_local` also handles the aware case and DST through `zoneinfo`.

The window helpers (`today`, `day_bounds`, `week_bounds`) remain the entries for query bounds. `to_local` is the entry for interpreting a value that has already been read. Together they are the whole contract: `user_tz` is still public because some callers genuinely need the zone itself (constructing a local wall-clock instant), but a read boundary that only needs to classify a stored instant uses `to_local`.

## Amendment: model-facing times are the local wall clock

A planner Capability that returns a stored instant renders it through `to_local` before the result reaches the model or a View payload; the raw UTC column is never the answer. The Assistant's system prompt grounds "now" in the user's zone and tells the model that tool datetimes are local, so an offset-free UTC echo is indistinguishable from a local wall clock and reads as a wrong write: on 2026-10-24 a correctly stored 14:53–16:23 IST slot came back from `planner.create_slot` as 09:23–10:53, and the Assistant told the user the planner had stored the wrong times. Every planner capability now shares one renderer (`_local_wall_clock`, `app/ai/capabilities/planner.py`) producing `YYYY-MM-DDTHH:MM` in `user_tz`, and a write result must equal `planner.show_day`'s rendering of the same block. Revisit only if a surface genuinely needs the instant rather than the wall clock, in which case it carries an explicit offset.
