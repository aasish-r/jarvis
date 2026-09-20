# Freeze the user-local clock contract

`backend/app/core/time.py` is the single seam for the user's clock: `today`, `now`, `day_bounds`, and `week_bounds` are its public entries, and `CapabilityContext` gains a `today: date` so capabilities read the user's local date from context instead of re-querying the database. We chose this because server-local `date.today()` and UTC `datetime.now(UTC).date()` are not the user's day, and letting each caller solve the clock independently made the boundary silent and untestable; resolving it once also keeps a unit of work internally consistent if it crosses local midnight. Revisit only if a capability needs a clock finer than the turn's date, in which case it calls `now`.

## Amendment: `user_tz` is public, and trust populates `today`

The seam has a fifth public entry, `user_tz`, alongside `today`, `now`, `day_bounds`, and `week_bounds`. Callers that convert between a local wall-clock and a UTC instant (task and planner scheduling, Telegram inbound, and the planner capabilities) need the zone itself, not just the day, so `_user_tz` is exported rather than duplicated or faked away. Read the zone through `user_tz`; never re-derive it.

`CapabilityContext.today` is a required field, populated once per capability execution by the trust seam (`app.ai.trust.run_capability`), which every execution path funnels through — the assistant turn, direct invocation, approval of a staged action, and undo. Capabilities read `context.today` and must never call `Date.today()`/`date.today()`; `user_tz` remains available when a capability genuinely needs the zone.
