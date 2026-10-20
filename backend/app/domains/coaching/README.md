# Coaching domain

Wave-1 foundations of the coach (epic #164). A coaching **signal** is a fact
computed deterministically from data the user already records; the coach decides
how to say it, never whether it is true. This domain owns the signal framework:
the value type, the one-signal-per-turn selection rule, the per-signal state row
that stops the coach repeating itself, and the declared per-domain read tuple.
It is a **leaf domain**: nothing here imports another domain's service, and no
other domain imports coaching.

**Status:** foundations only (#173 framework, #177 delivery policy). No route,
capability, prompt, bell item, notification or frontend is wired. `SIGNAL_READS`
is empty by design; the real detectors land with #176/#178/#181/#197/#198 and
append to it. Delivery surfaces are #179/#183/#186.

## Files

- `signals.py` — `Signal` value type (`kind`, priority, severity, `sample_size`,
  `minimum`, `statement`, `question`, `cooldown`, `due_at`, optional
  `ref_type`/`ref_id`), the fixed priority families and the proposed cooldowns.
- `context.py` — `CoachContext` (`db`, `user_id`, `today`, `tz`) and
  `coach_context(...)`, built through the ADR-0008 clock seam.
- `reads.py` — `SignalRead` type alias and `SIGNAL_READS: tuple[SignalRead, ...]`,
  the explicit extension point (no registry).
- `service.py` — `select_signal`, `record_signal_raised`,
  `record_signal_outcome`.
- `delivery.py` — delivery policy (#177): `DeliveryTier` (`instant | digest |
  quiet`), `DeliverySurface` (`priority_bell | digest | bell`), the instant
  allowlist, `compute_delivery`/`delivery_for`, and the no-interrupt seam.
- `models.py` — `CoachingSignalState`.

## Selection contract

`select_signal(ctx, reads=SIGNAL_READS, now=None) -> Signal | None`:

1. Runs the reads in tuple order; a read that raises is logged and skipped.
2. Drops signals whose `sample_size < minimum` and signals whose `due_at` is
   after `ctx.today`.
3. Dedupes by the derived `id` (`kind:ref_type:ref_id`), then loads the user's
   state rows once.
4. Eligible = not suppressed, and `last_raised_at + signal.cooldown <= now`.
5. Persists a row for **every eligible candidate** (insert-if-missing) so
   candidates that lose the turn are retried after the winner's cooldown.
6. Returns exactly one signal: minimum by `(priority, due_at or date.min, id)`.
7. Priority is static in v1; it never learns from answers.

Priority families (lower wins): due commitment `100` > fresh journal `200` >
pattern `300`. Family cooldowns proposed: 1 day / 3 days / 14 days, and two
consecutive `ignored` outcomes suppress a signal for 30 days — all confirmed at
Gate A.

## State row

`coaching_signal_state`, one row per `(user_id, kind, ref_type, ref_id)`:
`last_raised_at`, `raised_count`, `last_outcome`, `suppressed_until`. Timestamps
are stored naive UTC. `ref_type`/`ref_id` use an empty-string sentinel so the
unique constraint behaves the same on SQLite and Postgres (NULLs would be
distinct). Writes declare the `coaching` Effect token; no wire-format change.

The opener/delivery path is the only writer of "was it raised"; the model never
decides that. `record_signal_raised` increments the count and stamps the time;
`record_signal_outcome` records `ignored | answered | kept | moved | dropped`,
and two consecutive `ignored` outcomes set `suppressed_until`.

## Delivery policy (#177)

Ruling 20: the coach's agenda never interrupts a conversation. Every signal gets
a **computed** tier from its kind and its own outcome history; the model cannot
choose or promote one.

| Tier | Nominal rule | Surface (v1) |
| --- | --- | --- |
| `instant` | kind ∈ `INSTANT_ALLOWLIST` (`commitment_due`, `schedule_collision`, `safety`) | `priority_bell` — a priority bell item; **no push** (bell-only directive) |
| `digest` | default for every other kind | `digest` — batched into the daily summary (#186) |
| `quiet` | reached by decay from `digest` | `bell` — read/dismiss, no push |

- `compute_delivery(signal, state)` is the deterministic decision;
  `delivery_for(db, user_id, signal)` loads the state row and returns the plan
  (read-only — no state writes, no effect token).
- **Decay with silence:** a signal whose state row records `last_outcome ==
  "ignored"` is demoted one step (`instant → digest`, `digest → quiet`, `quiet`
  stays `quiet`). Engagement restores the nominal tier; nothing is ever promoted
  above nominal. Two consecutive ignores already set `suppressed_until`, so a
  suppressed signal never reaches delivery.
- **No conversation surface exists** and `may_prepend_to_reply()` is always
  `False`: a reply answers what was asked; the coach's agenda waits in a parking
  surface.
- Surfaces are wired elsewhere: bell items #179, seeded conversations #183,
  digest #186. `digest`-tier signals have no user-visible surface in wave 2.

## Gotchas

- Selection is a read-plus-persist: it inserts the candidate state rows but does
  **not** mark the winner raised. Call `record_signal_raised` after delivering.
- One signal per turn is the invariant; nothing here writes a bell item or a
  prompt. Delivery tiers are computed in `delivery.py`; their surfaces are
  #179/#183/#186.
- A due signal whose `sample_size` fell below its detector minimum stops being
  raised without any cleanup — reads recompute from data every turn.
- Consent filtering does not exist yet; when the first real read lands (#176+)
  it must read only consented families (#171/#187).

## Tests

- `backend/tests/domains/test_coaching_signals.py`.
- `backend/tests/domains/test_coaching_delivery.py` (tiers, decay, no-push,
  no-interrupt, no writes).

## References

- Issue #173 (framework), epic #164.
- Design record `.scratch/coaching/HANDOFF.md` §5.6, §5.7, §12 B2/I12.
- ADR-0008 (user-local clock), ADR-0007 (effect token amendment for `coaching`).
