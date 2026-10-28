# The quota cadence: "N times a week, any day"

## Context

Recurring tasks shipped as **date sets** (ADR-0037): a rule names dates, one
ordinary task row per named day, and unmarked days close quietly as Missed after
two days (ADR-0038). That is honest for "every day" or "Mon/Wed/Fri", and wrong
for the most common quantified promise people actually make: **"work out three
times a week"** — any three days. With a date set the product must either invent
weekdays the user never chose (and then mark the other days Missed), or refuse to
represent the promise at all.

#205 recorded the model decision and this ADR records its implementation: a quota
is a **cadence**, not a noun. It rides on the ordinary `TaskSeries` anchor, so
there is no `Habit`/`Quota` object, no new page, no second lifecycle, and no
provenance flag. The first shipped half of the feature (`feat/goal-commitments`,
ADR-0044) captured "3 times a week" as spread fixed days and explicitly deferred
this decision; this ADR reverses that compromise.

## Decision

### 1. A cadence discriminator on the same anchor

`TaskSeries` gains `cadence` (`date_set` | `quota`, server default `date_set`),
`period` (`week`; the Monday-anchored local week, the commitment read's anchor)
and `target_count` (1–7). `Task` gains `quota_target` — the target snapshot. One
migration, no backfill; every existing series stays a date set.

**A quota derives no dates.** `core/recurrence.py` is never called for one; the
materializer only considers `cadence == "date_set"` series, so a quota can never
create a row, flood the board, or become Missed. The cadence lives in
`domains/tasks/quota.py` (period span, validation, label, and the derived
`quota_statuses` read), not in the shared calendar math.

### 2. A log is an ordinary done task

"Log it" creates a normal `Task` with `status=done`, `completed_at=now`,
`scheduled_date=<user-local day>`, `series_id`, and `quota_target`. It needs no
new lifecycle: it is the board's crossed-off evidence, the goal effort count, the
completion history, the soft-delete/undo path and the `recurring=true` filter for
free. One log per local day, enforced by the existing `(series_id,
scheduled_date)` unique index; a duplicate is a 4xx. Deferring a log is rejected —
a recorded day that happened is not a plan to move.

### 3. Missed stays the only machine-written outcome

The only rows a quota writes are already `done`, and the Missed rule only closes
open occurrence rows, so a quota can never be "Missed" for using different days.
An unmet week is **derived** (`done < target`) and stated quietly; there is no
unmet status, no period-scoped close and no push. ADR-0038 is untouched.

### 4. The denominator is the target, snapshotted

`quota_statuses` counts done rows inside the local week and reads the target from
the period's first completion's `quota_target` (falling back to the current
target when a period has no completion). Changing the target therefore cannot
rewrite a week that has evidence. A period with no completions reads against the
current target — the accepted limitation of the snapshot design; a per-period
table was rejected as a second write path for a rare history case. Over-target
never inverts the ratio: `4 done this week`, not `4 of 3`.

### 5. Surfaces: existing gestures, no new screen

- **Board:** the read composes one derived quota card in TODAY while the target is
  unmet (`Work out · 1 of 3 this week · 2 left`) with one **Log it** gesture; it
  leaves once met. THIS WEEK shows the same single card, never seven.
- **Tasks week view:** one summary line above the columns (met quotas included);
  the completions appear on the days they happened.
- **Goals card:** the commitment row reads the same ratio (`cadence_kind="quota"`);
  its trail only ever marks days with a log, never a hollow "planned" ring.
- **Progress day detail:** `done` or `not done · 2 of 3 this week` — never the
  fixed-day copy.
- Read surfaces never gain a tick; the tick is the ordinary task completion.

### 6. Editing and stopping address the series

A fresh quota has no occurrence row, and the shipped repeat edit is addressed
through one (`update_task_repeat`). So this feature adds the first user-reachable
series-addressed write: `PATCH /api/tasks/series/{id}` changes the target/cadence
(quota → fixed days and fixed days → quota both allowed, future only) or stops it
(`repeat: null`). Logging gets its own route, `POST /api/tasks/series/{id}/log`.
The Assistant gets `tasks.log_quota` ("I worked out"), `tasks.update_series`
("make it 4 times") and the hidden `tasks.discard_occurrence` undo; both visible
tools are recorded in the ADR-0042 addendum.

### 7. Capture

The deterministic parser maps "N times a week" to a quota (the model is told the
same), overriding a wrong weekday/daily guess. Explicit named days beat a bare
count ("Tuesdays and Thursdays twice a week" is a Tue/Thu rule). The clarification
is one question — *"Any 3 days, or should I pick the days?"* — never a silent
choice, and the target never appears in the task title.

## Rejected alternatives

- **`Habit`/`Quota` object or table (O6).** Forbidden by #205 and ADR-0037; it
  duplicates the scheduler, the completion log and undo for data the task rows
  already hold.
- **A read-only "aim" on a daily rule (O1).** The rule still closes the four
  unmarked days as Missed — a met quota would display four failures.
- **A standing occurrence per week (O3).** One row for three acts either
  under-counts the goal three times or double-counts; it re-introduces an
  "open until met" lifecycle ADR-0034 removed and needs a Missed exemption.
- **Seven candidate days (O4).** Board flooding plus a period-scoped machine
  outcome, i.e. reopening ADR-0038.
- **Quota math inside `core/recurrence.py` (O5).** `occurrence_dates` cannot
  return "any 3 days"; teaching it to would widen the type every calendar caller
  (including the Planner's slot series) shares.
- **A Progress panel / dedicated quota page / second tick widget.** Duplicates
  what the board and the Goals card already show (ADR-0044 decision 3a).
- **Multiple logs per day / rolling periods / month periods in v1.** Each needs a
  new decision (uniqueness exception, a new anchor, a month-span helper) and can
  be added without changing the model above.

## Consequences

- **Additive migration**: four nullable/defaulted columns, no backfill; rollback
  drops them (quota anchors become unreadable date sets, so the downgrade
  documents that the cadence intent is lost while completion rows survive as
  ordinary done tasks).
- **The fixed-day compromise is reversed**: the parser, the create sheet and the
  Assistant all speak quota now; "N times a week" is no longer turned into
  invented weekdays.
- **Android is a known gap**: the device Today read returns task rows, and a
  quota has none, so the phone cannot show or log it until the additive envelope
  ticket (#279) ships. This is documented, not silent.
- **A one-log-per-day cap** means a 7/week quota is met exactly by logging daily;
  two sessions in one day are one log until a uniqueness exception is decided.
- **History has a soft edge**: past weeks with at least one completion keep their
  snapshot; a completely empty week reads against the current target.
- The commitment read (ADR-0044) gains a quota branch and keeps one counting
  contract; Progress passes `cadence_kind`/`planned_this_week`/`done_this_week`
  through untouched.

## Addendum (2026-10-27): the Android gap is closed (#279)

The additive envelope shipped: `GET /api/planner/device/tasks` now returns
`{tasks, quotas}` and `POST /api/planner/device/quota/{series_id}/log` logs one
completion for the device user's local today. Both defer to this decision's own
reads and writes (`quota_statuses` / `log_quota_occurrence`), reuse the single
`QuotaCard` shape, and are owner-scoped by device token; the log route appends no
Conversation message, like the other device writes. The read returns only unmet
cards (`include_met=False`) — Today is actionable, so a met quota leaves it exactly
as on the board — while the log response recomputes with `include_met=True`
passed explicitly (so a just-met card is returned; a device test pins the
final-completion case). Old APKs keep working: they already read the `{"tasks": [...]}`
wrapper and ignore `quotas`. The web↔Android quota surface now has parity; ADR-0031's
cache stays read-only (quota cards are live derived state and are never cached; the
log is network-only with no offline queue).

## Addendum (2026-10-28): month periods and counted logs (#310)

Two limits of the shipped v1 are lifted without changing the shape of the
decision: a quota is still a cadence on the same anchor (no `Habit`/`Quota`
object, no new page, no second lifecycle), and a log is still the ordinary done
task row.

### 1. A quota's period can be a week or a month

`TaskSeries.period` accepts `week | month`; the target bound is per period
(week 1–7, month 1–31), validated in the tasks domain (`quota.validate_quota`)
rather than by a wire schema, so every write path gets the same 4xx. The week
stays the Monday-anchored local week (`core.time.week_span`); the month is the
user-local calendar month. Both are derived spans, so nothing new is stored and
`core/recurrence.py` is still never called for a quota. Labels and progress
copy follow the period (`3 times a month`, `2 of 3 this month · 1 left`).

The same period-agnostic rule covers the surfaces: the repeat editor gains one
Week/Month choice inside its existing quota option, the Goals habit row and the
Progress day detail word `this week`/`this month` from the additive `period`
field the commitments read now carries, and the Tasks week summary line keeps
its place.

### 2. A log row is counted, not duplicated

The one-row-per-day rule stays: the `(series_id, scheduled_date)` unique index
is unchanged, so "twice today" cannot become two rows. Instead the row gains
`quota_count` (default 1, additive migration, `NULL` reads as 1 for pre-#310
rows), a repeated log increments it, and every counting read **sums** it rather
than counting rows. The quota status, the commitment read and the week line all
agree that two sessions today are 2 done, and an over-target period still says
`4 done this week`/`4 done this month`, never `4 of 3`.

The log route (`POST /api/tasks/series/{id}/log`) and `tasks.log_quota` accept
and echo the additive `count`, so Android and the Assistant can record a
double session without a second row. A duplicate log is no longer a 409; only
the narrow concurrent-insert race remains one.

The per-period snapshot is untouched (the first completion's `quota_target`
denominator), including its accepted limitation: an entirely empty period reads
against the current target because it has nothing to snapshot. Monthly periods
inherit that limitation exactly as weekly ones do.

### 3. One status rule and the evidence surface

This addendum also records the two neighbouring fixes that keep the cadence
honest: every status write (complete/skip/start/schedule/update/defer/restore/
bulk) now goes through one transition rule, so reopening a done or Missed row
clears its stamps; and the day surface derives a quiet Missed/owed evidence line
from the same occurrence rows, so a system close does not erase the day without
a trace. Neither adds a status, table, score or push.
