# Coaching domain

Wave-1 foundations of the coach (epic #164). A coaching **signal** is a fact
computed deterministically from data the user already records; the coach decides
how to say it, never whether it is true. This domain owns the signal framework:
the value type, the one-signal-per-turn selection rule, the per-signal state row
that stops the coach repeating itself, and the declared per-domain read tuple.
Detectors live in the owning domain; `reads.py` registers a thin adapter and is
the only place this domain imports another domain's read (the edge runs
`coaching -> owning domain`; no domain imports coaching, so the graph stays
acyclic). No other domain imports coaching; detectors read other domains
one-way (a `SignalRead` may use their models and consent helpers — e.g.
timetable sleep evidence, planner session feedback, settings consent), and that
edge never reverses.

**Status:** the signal framework (#173), delivery policy (#177) and reason
taxonomy (#178) run real detectors on `SIGNAL_READS` (#195's
declared-vs-inferred timetable gap read, #178's missed-reason mix, #197's
free-block offer, #198's sleep deviation and #187's health/period context).
#180 ships the first coaching contact as a bell `coaching_offer`. #183 ships
the check-back half of Slice 1, retargeted from the deleted commitment object
to an **overdue task**: opening the bell item seeds the conversation, and
`coaching_delivery_events` records sent/opened/ignored/skipped. The day loop
ships in #182: dispositions with reasons, the plan-vs-actual read and three
routing-scoped Capabilities, plus #199's server-composed day line and its
`GET /api/coaching/day-line` route. Since #206 the loop resolves at the moment
of truth — one end-of-slot check-in push, a real Move, day-scoped dispositions
— and #210 retired the batch day-close signal and card, so `SIGNAL_READS` has
no day-close detector.
Journal mining (#181) produces task candidates for the user to approve; #184 is
the method contract. #186 adds the daily digest (digest-tier signals batched
into the 22:00-local daily summary, answerable one tap at a time) and #188 the
four-step weekly review with its behaviour contract. A promise is an ordinary
task, so this domain has no commitment model, status, signal or Capability. No
push and no prompt are wired here.

## Files

- `signals.py` — `Signal` value type (`kind`, priority, severity, `sample_size`,
  `minimum`, `statement`, `question`, `cooldown`, `due_at`, optional
  `ref_type`/`ref_id`), the fixed priority families and the proposed cooldowns.
- `context.py` — `CoachContext` (`db`, `user_id`, `today`, `tz`) and
  `coach_context(...)`, built through the ADR-0008 clock seam.
- `reads.py` — `SignalRead` type alias, `SIGNAL_READS: tuple[SignalRead, ...]`
  (the explicit extension point, no registry), and the six registered
  detectors: #195's `timetable_gap_read`, #178's `read_missed_reason_mix`,
  #197's `free_block_read`, the domain's own `health_context_read` (#187),
  #198's `sleep_deviation_read` (which injects the declared sleep windows from
  `timetable.service` so the sleep domain never imports the timetable domain)
  and #222's `task_stale_read`.
- `task_stale.py` — the board's stale-card detector (#222): an open task parked
  (unscheduled or carried) at least 14 days or explicitly moved at least three
  times, stated with the real number, at priority 250 and a seven-day cooldown.
  `stale_tasks` is the shared, ordered trigger read (`StaleTask` carries the
  parked count and which rule caught it) and `task_stale_read` adapts it into
  signals; the board's "Worth a look" group reads the same facts. It reads the
  tasks models only (coaching -> tasks).
- The assistant-facing read `coaching.board_context` lives in
  `backend/app/ai/capabilities/coaching_board.py`: `{date?}` → `{date, counts,
  today, someday, coach_order}` from the whiteboard read (read-only,
  owner-scoped). The Assistant prompt tells it to call this when the user opens
  a discussion about the board or a coach suggestion, then give one concrete
  recommendation naming the task.
- `board_rank.py` — the model-ranked Coach order for the SOMEDAY drawer (#6,
  round 2): grounded facts for every owned SOMEDAY card, one validated LLM call,
  strict exact-id coverage, and the deterministic whiteboard coach order as the
  fallback. Read-only: no writes at all.
- `board.py` — the board's deterministic observe read (#222/#229): at most one
  digest/quiet-tier observation (reusing the selection contract), one ambient
  line for the overcommitted day shape, up to two suggestions per destination
  section, one learning card gated by `journal` consent, and the `more`
  disclosure. Suggestions say where an accept puts the card: `today` holds the
  carried card, a card due today or overdue, and the one quick win; `this_week`
  holds cards due inside the next seven days and carries each card's target due
  date (`on_date`); `worth_a_look` holds parked cards and is Discuss-only. A
  card appears once across sections and never repeats the task the observation
  names; the observation carries that task id as `subject_task_id` so the
  sticky client note can keep the same promise after a later read. Gated by
  `Initiation.BOARD`. Its only write is `record_signal_raised`;
  it never writes a task, notification, bell item or Conversation message.
- `reasons.py` — the single reason vocabulary: the closed eight-value `Reason`,
  `reason_from_legacy` (the boundary onto the planner's five stored missed
  reasons), the §5.11 meaning/intervention copy, and the
  `read_missed_reason_mix` `SignalRead`.
- `service.py` — `select_signal`, `record_signal_raised`,
  `record_signal_outcome`.
- `delivery.py` — delivery policy (#177): `DeliveryTier` (`instant | digest |
  quiet`), `DeliverySurface` (`priority_bell | digest | bell`), the instant
  allowlist, `compute_delivery`/`delivery_for`, and the no-interrupt seam.
- `digest.py` — the daily digest (#186): `build_digest`, `pending_digest`,
  `answer_digest_item`, the `DIGEST_CAP = 3` rule, and the carry-once assembly.
- `digest_models.py` — `CoachingDigestItem`, the persisted snapshot of one
  answerable observation in a day's digest.
- `digest_router.py` — `GET /api/coaching/digest` and
  `POST /api/coaching/digest/{item_id}/answer` (mounted by the Lead in
  `app/main.py`).
- `first_run.py` — the first-observation detector (#180): planner plan fidelity
  over the seven completed user-local days, with the consent/push gates, the
  evidence-bearing deterministic wording and the one-shot signal kind.
- Check-back staging lives in `suggestions/check_backs.py` (#183):
  `stage_due_check_backs` raises the user's one due check-back for the local day
  and marks the signal raised; `stage_due_check_backs_for_all_users` is the
  hourly job body.
- `delivery_models.py` — `CoachingDeliveryEvent` and `record_delivery_event`: the
  append-only sent/opened/answered/changed/ignored instrumentation (#183).
- `disposition_models.py` — `CoachingDisposition`, the one shared resolution row
  (`ref_type` ∈ `time_block | task`, `status` ∈ `done | moved | dropped`, the
  eight-value `reason`, a nullable `note` and `resolved_at`, plus #207's
  `resolution_day` and structured `destination`).
- `dispositions.py` — the day loop (#182/#207): `list_day_items` (day-scoped
  disposition join), `unresolved_day_items`, `set_disposition` (including the
  real reschedule behind a move) and `plan_vs_actual`, with the
  `DayItem` / `PlanVsActual` value types.
- `day_line.py` — the server-composed day line (#199): one quiet sentence, its
  semantically labelled segments (`done`/`moved`/`dropped`/`free`), or `None` at
  zero.
- `review.py` — the weekly review (#188): `current_review` (the start path),
  `read_review` (a pure read), `answer_step`, the draft value types and the
  step-four write (one series and one behaviour contract).
- `review_models.py` — `CoachWeeklyReview` (the resumable four-step draft) and
  `CoachBehaviourContract` (anchor / bad-day minimum / if–then, keyed by user,
  week and behaviour).
- The day-line HTTP route lives in the shared surface module
  (`backend/app/api/coaching.py`, #199/#203) because it must accept the phone's
  device token: `GET /api/coaching/day-line` returns the one snapshot both
  clients read (`date`, `as_of`, `line`, `segments`, `zero`). The digest route
  belongs to its own lane.
- `journal_mining.py` — journal mining (#181): the deterministic three-way
  classifier, `mine_entry`, the content-hash dedupe and the nightly batch
  `mine_pending_journals`.
- `methods.py` — the coach's method as data (#184): `CoachMethod`,
  `COACH_METHODS`, the fixed `CORE_RULES`, `enabled_methods`,
  `method_is_enabled`, `describe_enabled_methods`.
- `models.py` — `CoachingSignalState`.
- `mining_models.py` — `JournalMineMarker`, the per-entry content-hash dedupe row
  (#181); imported from the package initializer so `create_all` sees it.
- `health_context.py` — the `health_context` detector (#187): period overlap and
  short-sleep clusters among the last misses, asked as one question, gated on
  both off-by-default health families.

## Reason taxonomy (#178)

The closed eight-reason vocabulary is `no-cue`, `capacity`, `too-hard`,
`unclear`, `avoidance`, `no-longer-matters`, `context-changed`, `replaced`
(§5.11). The planner's legacy five-value `SessionMissedReason` is translated at
the read boundary, never migrated: `tired→capacity`,
`interrupted→context-changed`, `avoiding→avoidance`,
`unclear_what_to_do→unclear`, `chose_something_else→no-longer-matters` (decided
on #178: legacy rows captured no replacement, so the honest value is "stopped
mattering"; a named replacement is the future disposition's `replaced` path).

`read_missed_reason_mix` returns at most one pattern signal: the dominant reason
across the last 8 classified misses, stated with its occurrence count (Ruling 3
— no calendar window), fired when at least 5 are classified and the dominant
reason reaches 60% of them. It reads session feedback under the
`calendar_timetable` consent family.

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

Priority families (lower wins): overdue task `100` > fresh journal `200` >
board stale card `250` > pattern `300`. Family cooldowns proposed: 1 day / 3 days / 14 days, and two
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
`record_signal_outcome` records `ignored | answered | done | moved | dropped`,
and two consecutive `ignored` outcomes set `suppressed_until`.

## First observation (#180)

Ruling 15: the coach introduces itself by noticing something true, not with an
onboarding screen. `first_run.first_observation(db, user_id, *, today=None)`
returns one `Signal` (`kind="first_observation"`, pattern priority, ref-less) or
`None`:

- **Data:** the user's own planner history — `focus`/`task` blocks with status
  `done | missed` over the **seven completed user-local days** before today
  (ADR-0008 clock). No journal, health, sleep, cycle or calendar-title data.
- **Grounded:** at least `FIRST_OBSERVATION_MIN_BLOCKS = 3` finished blocks **and**
  at least one miss; the statement states the counts and, when ≥2 misses started
  at local hour ≥14, names that time-of-day evidence. Weeks with nothing missed
  are silent.
- **Gates:** the `calendar_timetable` consent family (#171) is on, and the push
  level allows `Initiation.REFLECTION` (level ≥2, #170). Level 1 means no first
  contact. Zero data, below threshold, consent off and errors all stay silent.
- **One-shot:** staging it (in `suggestions/first_run.py`) writes the existing
  `CoachingSignalState` row (`kind="first_observation"`, ref-less) via
  `record_signal_raised`; the bell `coaching_offer` is the user-visible audit.
  No migration.

## Journal mining (#181)

Ruling 9: the journal is a first-class capture source, quoted and not audited.
It is also the only source that needs a filter — most of what is written there
is thinking out loud, not an intention. `journal_mining.mine_entry(db, user_id,
entry, *, today=None)` classifies each sentence deterministically (no LLM) and
takes **at most one candidate per entry**:

| Sentence | Treated as | Stored as |
| --- | --- | --- |
| "I'll run Tuesday and Thursday" | explicit intention | one bell `coaching_candidate` |
| "I should probably get back into running" | ambiguous intention | one bell `coaching_candidate` |
| "This week was brutal" | reflection | nothing (the coach may still offer a plan) |

- **Explicit** means a first-person future claim (`I'll`, `I will`, `I'm going
  to`, `I plan to`, `I intend to`, `I promise`). `Maybe I'll…` is deliberately a
  hedge, not a claim. The first such sentence wins; an earlier hedge does not
  outrank a later explicit intention.
- **Ambiguous** means `I should`, `I want to`, `maybe I'll`, `I've been meaning
  to`. Both kinds become a candidate whose body is exactly "You wrote: “…” — add
  this as a task?" (never "you promised"). Nothing is stored as a task until the
  user approves the candidate; the `what` stored for approval strips the hedge
  ("get back into running").
- **Reflection** is everything else, including entries with no sentences. It is
  processed and marked, but creates no candidate.
- **Provenance** is the point: the candidate carries `input_source_id` (the
  `input_sources` row), the `quote` (the sentence) and `source_date` (the entry
  date), so the bell can say "you wrote on Tuesday…" and approval creates a Task
  with `source_id` set. `due_date` comes from the shared deterministic parser in
  `app/ai/journal_intent_text.py`.
- **Dedupe** has two layers: the candidate creator dedupes `(journal source,
  quote)` while pending, and `JournalMineMarker(user_id, input_source_id,
  content_hash)` means an unchanged entry is never mined twice. Editing the
  entry changes the hash, so only that entry is re-mined.
- **Consent**: the batch pass checks the `journal` consent family once per user.
  Switching it off stops new candidates and deletes nothing.
- **Batching**: `mine_pending_journals(db, *, today=None)` scans entries with
  `extraction_status` in `pending | stale | extracted`, skips entries whose
  marker already matches, commits **per entry**, and swallows/logs a failure so
  one bad entry cannot roll back the rest. It returns the number of entries
  processed. The scheduler calls it after `extract_journal_for_user`;
  `journal/` imports no suggestions and saving an entry costs nothing extra.
- **Boundary note**: `suggestions/journal_mining.py` stages the candidate through
  `suggestions.coaching.create_coaching_candidate`, the bell adapter. Approving a
  candidate creates a Task through the tasks create seam, so the upward edge is
  `suggestions -> tasks`; it is recorded in `tests/test_domain_import_graph.py`
  the same way #179 recorded `conversation <-> suggestions`.

## CoachMethod (#184)

Ruling 22: anchoring is a core principle **and** a method, not a prompt line.
`methods.py` makes the method data so the user can turn optional strategies off
and the model cannot invent one that is switched off.

| Key | Name | Applies when |
| --- | --- | --- |
| `anchor_if_then` | Anchor with if–then | the trigger was missing ("I forgot") or the behaviour is new |
| `smallest_step` | Smallest step | the plan is too hard, or capacity is genuinely short |
| `obstacle_contrast` | Obstacle contrast | the same obstacle has derailed it before |
| `coping_plan` | Coping plan | a lapse risks becoming a stopped plan |
| `fresh_start` | Fresh start | the context changed and the old plan no longer fits |

- Each `CoachMethod` carries `key`, `name`, `what_it_does`, `when_it_applies` and
  `example`. `enabled_methods(settings)` returns the enabled ones in catalogue
  order; `method_is_enabled(settings, key)` is the single switch; unknown keys
  are never enabled.
- `CORE_RULES` is fixed **structure**, not a setting: ask, don't prescribe;
  give every resolution a reason; state honest numbers (sample sizes); no shame
  mechanics (no streaks, scores or debt). It cannot be switched off, and it is
  not stored in `UserSettings`.
- `describe_enabled_methods(settings)` is the deterministic prose a prompt or
  tool output can carry. It always states the core rules and names exactly the
  enabled methods; with everything off it still gives a usable instruction: ask
  what would help and offer a plain plan.
- The `coaching.methods` Capability (`app/ai/capabilities/coaching_methods.py`,
  read-only) returns `{methods: [{key, name, when_it_applies}], core_rules:
  [...]}` for the caller. It is not added to the default registry in this slice.
- v1 has no per-goal overrides: the method set is one global per-user setting,
  like consent and push level.

## Delivery policy (#177)

Ruling 20: the coach's agenda never interrupts a conversation. Every signal gets
a **computed** tier from its kind and its own outcome history; the model cannot
choose or promote one.

| Tier | Nominal rule | Surface (v1) |
| --- | --- | --- |
| `instant` | kind ∈ `INSTANT_ALLOWLIST` (`task_overdue`, `schedule_collision`, `safety`) | `priority_bell` — a priority bell item; **no push** (bell-only directive) |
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
- Surfaces are wired elsewhere: bell items #179, seeded conversations #183.
  `digest`-tier signals are batched by the daily digest (#186, below). No
  delivery tier writes a notification in this wave (bell-only directive).

## Daily digest (#186)

Ruling 20, tier 2: the default home for an observation is the evening journal
moment, not an interruption. `coaching/digest.py` assembles the day's digest and
the daily summary (`daily_reflections`) persists and narrates it.

- **Only digest-tier signals.** A candidate enters the digest when
  `compute_delivery(signal, state).tier is DeliveryTier.DIGEST`. An `instant`
  signal (`task_overdue`, `schedule_collision`, `safety`) never appears — it
  belongs in the priority bell — and an `ignored`-demoted signal waits in the
  quiet bell. Check-backs are therefore absent by construction, not filtered
  twice.
- **Same eligibility as selection.** The digest reuses the framework's
  sample-size, due-date, dedupe, cooldown and suppression rules; it only changes
  the final cut from "the single best" to "all digest-tier candidates".
- **Cap and carry-over.** At most `DIGEST_CAP = 3` items per user-local day.
  An unanswered pending item is copied to the next day with `carried_from` set
  and expires on its original day; a copied item is never copied again. Carried
  items consume the cap before fresh signals. A fresh item stamps
  `record_signal_raised`, so its cooldown applies; a carried copy is not
  re-raised.
- **Idempotent.** A day with rows is returned unchanged; the unique
  `(user_id, day, kind, ref_type, ref_id)` key is the last line of defence.
- **Answers teach the framework.** `answer_digest_item` accepts a
  `done | moved | dropped` disposition and one of the eight reasons, stores the
  item as `answered` with `answer_reason`, and records the matching signal
  outcome (`done`, `moved`, `dropped`). A reason is required; a bad
  status or reason is a `ValueError` (HTTP 400).
- **HTTP.** `GET /api/coaching/digest?date=YYYY-MM-DD` returns
  `{date, items, cap}` and assembles the day if it is missing;
  `POST /api/coaching/digest/{item_id}/answer` takes `{status, reason}` and
  returns the item. Another user's item is indistinguishable from a missing one
  (404).
- **Orchestration.** `app/ai/coaching_digest.py` is the only module that imports
  both domains: `generate_daily_with_digest` builds the digest, then calls the
  existing daily-reflection generator with a frozen payload, so the narrative
  and the answerable list cannot drift. No notification rows are written.

Writes declare the `coaching` Effect; the daily-reflection write declares
`journal` as before. Schema: table `coaching_digest_items` plus
`daily_reflections.digest_items` (JSON); the Lead owns the migration.

## Check-back delivery (#183)

Ruling 20: an overdue task waits in the bell and seeds a conversation only when
the user opens it. `suggestions.check_backs.stage_due_check_backs(db, user_id,
*, today=None) -> Suggestion | None` is the whole staging rule:

1. **Overdue, open tasks.** The read takes open, non-deleted tasks whose
   `due_date < today` (the coach asks the day after the task was due), ordered
   `(due_date, created_at)` — the longest-overdue first; `today` defaults to the
   user-local clock (ADR-0008).
2. **One waiting per user.** A pending, unexpired `coaching_check_back` is
   today's raise, so a second run (the hourly job re-firing, a retry) stages
   nothing. Expiry is the raise day, so tomorrow the old item is simply stale.
3. **Only the first eligible task.** Signals the framework has silenced
   (`is_eligible`: suppression, or the one-day cooldown after a raise) are
   skipped, and the oldest remaining task is raised.
4. **Bell only, never a push.** `delivery_for` computes the plan: `task_overdue`
   is in the instant allowlist and the directive is bell-only, so the nominal
   surface is a priority bell item. An ignored signal is demoted by the policy,
   but a check-back has no digest home (#186 does not duplicate one): the
   demotion costs it its priority, not its place (`check_back_surface`). That is
   what lets the second ignore happen and the suppression rule mean something.
5. **Deterministic bookkeeping.** A successful raise calls
   `record_signal_raised` and appends a `sent` delivery event; the pending
   coaching cap is the creator's (at most 5 items, no queue/eviction), and a
   capped run stages nothing and marks nothing.

`stage_due_check_backs_for_all_users(db, *, today=None) -> int` is the job body:
it iterates users with an overdue task, commits per user and swallows/logs a
per-user failure (the `core/scheduler.py` style), returning the number of
check-backs newly staged. It is not registered by this domain; see the
`coaching_check_backs` hourly registration (minute 10) in the scheduler.
`POST /api/coaching/check-backs/{id}/skip` snoozes the check-back one local day
without touching the task: it writes a `skipped` delivery event and suppresses
the signal until the next local midnight (a skip is not an ignore, so it does
not count toward the two-ignore silence).

**Instrumentation.** `coaching_delivery_events` is append-only — the current
`Suggestion.status` cannot answer "how often was this ignored", because it is
overwritten as the row resolves. One row per fact:

| Event | Written by | Meaning |
| --- | --- | --- |
| `sent` | `suggestions.check_backs.stage_due_check_backs` | the check-back was staged |
| `opened` | `POST /api/conversation/coaching/check-backs/{id}/seed` | the user opened it; the question was appended to the conversation |
| `ignored` | `suggestions.service.dismiss_suggestion` | the bell item was dismissed while the task was open |
| `skipped` | `suggestions.check_backs.skip_check_back` | the user snoozed it one day |
| `answered`, `changed` | reserved for the resolution path | not written by the current slice |

All rows carry `kind="task_overdue"` and the typed ref `ref_type="task"`,
`ref_id=<task id>`, so sent → opened → answered is one join per task. Writes
declare the `coaching` effect. Dismissing is also fed to the framework
(`record_signal_outcome(..., "ignored")`), so two ignores set
`suppressed_until = now + 30 days` and the next run stages nothing.

**One `opened` per raise.** The seed route is idempotent per staged check-back,
not per thread position: the pending `Suggestion` is the raise's identity. It
asks `coaching.delivery_models.has_delivery_event` whether an `opened` row
exists at/after that suggestion's `created_at`; if so it appends nothing and
writes no second event, whatever the last message is (re-opening after a reply
used to stack the deterministic question again). The question itself is matched
anywhere in the *active* conversation, so a re-tap returns the message already
in the transcript. If `POST /api/conversation/clear` removed the thread, the
question is re-seeded into the fresh conversation — the user must still have one
place to read it — while the raise stays one `opened` (the metric counts the
user's open, not the message rows). An `opened` from an older raise of the same
task is outside the window and does not silence a new raise. The event history
is read, never rewritten: the table stays append-only.

**No interruption by construction.** Staging writes a `Suggestion`, the signal
state and one event row: zero `Notification` rows and zero conversation
messages. Opening (the seed route) is the only conversation write in the loop.

## Day loop (#182)

An ended day item is resolved by the gesture that ends it: the tick writes
`done`, the cancel writes `dropped`. There is no machine guess and no separate
resolution workflow — the auto-miss sweep is retired, so `missed` is only a
legacy row state that the day surface may still read (no automated path writes a
new one; the only writer left is the explicit session check-in on the
Android/assistant path, where the user's own answer says they missed it). Since
#206 the record happens at the moment of truth instead of in a batch:

- **One ask, at the end of the slot.** A planned `focus` or `task` block that
  ends without a disposition gets exactly one push at `ends_at + 10 min`
  (`focus_checkin` / `task_checkin`, #209) that deep-links to
  `/planner?slot_id=<id>&action=resolve` and scrolls to and highlights the
  block, where the block's own tick/cancel gestures are the resolution.
  `in_progress` blocks, done/cancelled/moved blocks, all-day tasks and users
  with push off get none. There is no all-items batch surface and no next-day
  ask: #210 retired the day-close signal and card, so no detector can
  re-introduce batch reconciliation.

- **One shared table.** `coaching_dispositions`, one row per
  `(user, ref_type, ref_id)`. `ref_type` is `time_block | task`, `status` is
  `done | moved | dropped`. `reason` is one of the eight (§5.11) and is optional
  for every outcome: unnecessary for the one-tap `done`, optional for `moved`,
  and optional for `dropped` (#207/#223) — the gesture is the record. `note` is
  the user's own words and `resolved_at` is when they closed it.
  `resolution_day` is the user-local day the outcome belongs to and
  `destination` is where a moved item went (block start/end + recurrence scope,
  or task date/time/backlog) — both added in #207. A disposition is a fact about
  one resolution, not a column on the work item, so the same item can be
  resolved twice with different reasons over time.
- **Day-scoped, so a move reopens the destination.** `list_day_items(db,
  user_id, day)` returns the local day's focus/task blocks and tasks with
  `scheduled_date = day` (soft-deleted and skipped rows excluded) and attaches a
  disposition **only when its `resolution_day` is that day**. A block moved from
  Monday to Tuesday therefore keeps Monday's row and is an ordinary unresolved
  plan item on Tuesday; `unresolved_day_items` follows automatically.
- **`set_disposition(...)`** validates the ref belongs to the user (and to
  `day` when given), upserts the single row, and applies the real write through
  the owning service (#207):
  - `done` → `planner.complete_slot` (a planned **or legacy missed** block; one
    tick ends either), `planner.finish_focus_session` for a running focus
    session, or `planner.mark_missed_session_done` for a caller that needs the
    narrow legacy transition; `tasks.complete_task` for a task.
  - `moved` with a destination → the block is rescheduled through
    `update_occurrence_with_scope` (scope `this | following | all`, default
    `this`; one-off blocks use `update_slot`) and a legacy `missed` block is
    reopened to `planned`; a task goes through `tasks.schedule_task`, or
    `defer_task(None)` for `backlog`.
  - `moved` without a destination → the deprecated Android shape: recorded, not
    rescheduled, logged as such.
  - `dropped` → the planner's scoped delete (`delete_slot`) for a block that is
    not already cancelled: `this` cancels the occurrence, `following` ends the
    series before it, and `all` deletes the series. The cancel popover therefore
    offers recurrence scope in the one write that records the outcome; a legacy
    `missed` row is ended by the same gesture. A task goes through
    `tasks.skip_task` so it leaves the day plan. Scope is only valid on
    `dropped`: sending it with `done`/`moved` is a `ValueError` (HTTP 400), as is
    an unknown scope.
  Repeating the same outcome (same status, reason, note, destination) is a
  no-op, so the loop is idempotent; the same item moving again updates
  `destination` and `resolution_day`. Writes declare `coaching` and
  `dayPlan:<resolution_day>` (even when the caller omitted `day`), and clear any
  pending `focus_checkin`/`task_checkin` notification for the item.
- **`plan_vs_actual(...)`** reports planned minutes (non-cancelled blocks that
  day) and **away** minutes: cached calendar busy time overlapping those blocks.
  It never reads focus ratings or attention telemetry and its label never claims
  focus, productivity or distraction. An unknown/stale calendar contributes
  zero, never a guessed number.
- **No automated resolution.** Unfinished items stay unresolved until the user
  says what happened; nothing flips a live block on a timer.

The day-line read (#199) composes one quiet sentence from the day's resolutions
— the rows whose `resolution_day` is that day, so a move made on Monday counts
on Monday — and the timetable's largest free window ("2 done · 1 moved · free
15:00–17:00"). It is not a signal and not the digest: no question, no advice, no
signal-state write, and it hides entirely when there is nothing true to say. The
line travels with its own segments, and `/api/coaching/day-line` (shared surface
module) returns the same `{date, as_of, line, segments, zero}` snapshot to web
and Android; `date` defaults to the user's local today and the Journal passes
the day it is showing (#203). The web home idle pane is not a day-line surface.

## Weekly review (#188)

Slice 3 is a **rewrite of the weekly surface**, not a second review. The review
is four steps and stops; step 5 means complete. There is no milestone rung and
no fifth WOOP turn (Ruling 2).

| Step | What the user sees | What the server does |
| --- | --- | --- |
| 1 | planned / done / moved / dropped / open | counts only — never a score, rate or target |
| 2 | one pattern, stated with its sample size | computed once from the week's own records |
| 3 | one change | requires a non-empty sentence |
| 4 | behaviour + anchor + bad-day minimum + if–then | creates one series and one contract |

- **Draft and resume, never a read-time side effect.** `CoachWeeklyReview` is
  one row per user and reviewed week (`uq_coach_weekly_reviews_user_week`).
  `current_review` creates it when it does not exist — the explicit start
  (`POST /review/start`), an answered step or the Capability — while
  `read_review` only reads: opening the journal must not conjure a review the
  user never opened, or the card becomes permanent noise. The default week is
  `_default_review_week`: Sunday is the weekly moment, when the reflection for
  the week that is ending has been generated beside the review, so Sunday
  reviews the current week; every other day reviews the week that ended on the
  previous Sunday (it is complete, so its numbers cannot move under the user —
  ADR-0008). `step` is the only progress marker, so every answered step is
  persisted and the surface can be left and resumed. Re-answering is allowed for
  the current step and the one immediately before it (retry-safe), never a skip:
  an unknown or out-of-order step is a `ValueError` (HTTP 400).
- **Numbers.** `list_day_items` for the week's seven local days, one bucket per
  item: a disposition wins over the planner's guess (`done → done`, `moved`,
  `dropped`), a done block/task is done, everything else is open. `plan_vs_actual`'s done-count and this read agree because both
  follow `_is_resolved`.
- **Pattern.** Prefers the closed reason mix among the week's moved/dropped
  dispositions (≥2 resolved items, dominant ≥2), then the weekday the
  unfinished items fell on (≥2), then the plain done-of-planned count. Every
  branch states its occurrence count; an empty week says "nothing was planned"
  with sample size 0. No calendar window and no percentage (Ruling 3).
- **Behaviour is a series.** Step 4 creates an ordinary `SlotSeries` through
  `planner.create_series` — no second behaviour object — with a weekly Monday
  09:00 placeholder (the anchor text is the real cue; the user can retime the
  block), scoped to the week being set (`week_start + 7 … week_start + 13`,
  source `coaching_review`). Materialization stays the planner's lazy job.
- **The contract.** `CoachBehaviourContract` stores the three things a
  recurrence rule cannot: `anchor`, `bad_day_minimum`, `if_then`, plus
  `series_id`, keyed `(user, week, behaviour)`.
- **No separate promise object.** The behaviour is an ordinary series the
  planner materializes; its slots are resolved through the day loop like any
  other planned block. Nothing is written to a commitment table.
- **Idempotent.** A retry of step 4 reuses the same series (title/notes update)
  and the same contract row, so a correction is not a second behaviour.
- **Surfaces.** `GET /api/coaching/review/current` (a pure read; 404 when no
  draft exists for the default or explicit week), `POST /api/coaching/review/start`
  (the weekly-moment button) and `POST /api/coaching/review/answer` live in
  `app/api/coaching.py` and match
  `frontend/src/types/coaching.ts::WeeklyReviewDraft` exactly. The
  `coaching.review_week` Capability (`write`, routing-scoped on week / weekly /
  review / woop / behaviour / anchor) reads the draft (creating it, because the
  user asked for the review) and optionally advances one step via `advance`.
  `frontend/src/components/WeeklyReviewCoach.tsx` answers one step at a time and
  is shown only at the weekly moment (the weekly reflection is on screen); off
  that surface it keeps only a started, unfinished review so that review can be
  resumed, and hides an untouched or finished one.
- **Writes** declare `coaching`, and the series writes also declare `dayPlan`.

## Health and period context (#187)

Ruling 17: the coach **may** read health and sleep; it may **never act on that
context without asking**. `health_context.health_context_observation(db,
user_id, *, today=None) -> Signal | None` returns at most one `health_context`
signal at pattern priority, and its only content is an observation plus a
question. It never proposes a plan change, never states how it knows, and writes
nothing (no disposition, no plan, no signal state — `select_signal` owns the
state row, the delivery path owns the raise).

- **Data.** The last `MISS_SAMPLE_SIZE = 5` missed blocks, counted rather than
  windowed (Ruling 3), converted to user-local dates. Health context comes from
  the health domain's own reads: `period_overlap` over the miss dates (a day
  with a recorded period, never a derived cycle phase) and
  `sleep.read_sleep_inference` (only `signal_eligible` nights — #194 already
  excluded phone-only and low-confidence inference).
- **Two observations, one signal, period first.** (1) At least
  `HEALTH_CONTEXT_MINIMUM = 2` misses landed on a recorded period day
  ("2 of your last 3 misses landed on a day your period was recorded."). (2) At
  least two misses followed a signal-eligible night under
  `SHORT_SLEEP_MINUTES = 360` ("2 of your last 3 misses landed on nights with
  under 6 hours' sleep."). Both ask "is that the pattern here?" — the user
  answers, the coach does not conclude. The period observation wins when both
  are true, because it is the more specific context.
- **Consent.** Both `activity_health` and `cycle` must be on (both default off);
  reading the misses also needs `calendar_timetable`, the same family the
  missed-reason mix uses. The gates run **before** any health, sleep or planner
  query, so a switched-off family costs one settings read and nothing else.
  Switching a family off stops the read and deletes nothing.
- **Signal shape.** Ref-less (`kind="health_context"`), so one 14-day pattern
  cooldown covers the condition instead of a new identity per miss day; no
  `due_at`; `sample_size` is the real number of misses examined, so the count in
  the sentence is always the count that fired.
- **No capability.** The signal framework is the delivery path; there is
  deliberately no plan-changing tool for this context.

## Board coach surface (#222, #229)

Board suggestions are structured for the client's Discuss message and for the
margin's destination sections: `{id, title, reason, kind, section, task_title,
task_id, on_date}`. Every suggestion names a real card, so `task_title` and
`task_id` are always present; `on_date` is the target day of an
`Add to this week` accept and is null for every other kind. Kinds and their one
destination: `carried` / `due_today` / `quick_win` → `today`; `due_this_week` →
`this_week`; `stale` → `worth_a_look`. Reasons are plain human phrases ("carried
3 days", "due 2 days ago", "quick win · 25 min", "due Thu 27 Oct", "parked 21
days · moved 4×"). The client composes the chat message; no instruction sentence
is ever passed as a task name.

The overcommitted day shape is **not** a suggestion: it is the margin's one
ambient line ("5 cards today and about 2 h 30 min of work — more than a day
holds?"), so the line and the cards never restate each other. Sections hold at
most two cards, a card appears in one section only, and the task the raised
observation names is never repeated as a card — the observation carries it as
`subject_task_id`, and the client applies the same rule when its sticky note
outlives the read that composed it.

Accepting a suggestion is **one board gesture on the card it names**, never a
create (review round 4). `carried` → `Keep it today`; `due_today` and
`quick_win` → `Add to today`; both go through the board's `tasks.board_update`
place-today gesture. `due_this_week` → `Add to this week`, which passes the
card's own due date as `on_date` so the card lands on its deadline day rather
than blindly tomorrow. `stale` is a question ("keep it or let it go?"), so a
one-tap accept would have to guess the answer: it is Discuss-only. The coach
still never creates, moves or merges a task on its own, and an accepted
suggestion is dropped from later observes in the session (an undo re-enables
it). The old accept path called `tasks.create` with the instruction line as the
title, so every tap appended a junk card and the same suggestion returned
forever; both the append and the repeat are what the round-4 review removed.

`POST /api/coaching/board/rank` (`{date?}`) returns the drawer's intelligent
Coach order `{date, source: "model"|"fallback", ranking: [{task_id, reason}],
generated_at}`: grounded SOMEDAY facts go to the configured LLM once, and any
invalid answer (malformed JSON, unknown/duplicate/missing ids, exception, empty
backlog) falls back to `tasks/whiteboard.py`'s deterministic comparator and
reasons. It is read-only and never touches the board read, signals, bells or the
Conversation.

`POST /api/coaching/board/observe` (`{date?, trigger}`) composes the board's one
observation, one ambient line, up to two suggestions per destination section and
one grounded learning card; `POST /api/coaching/board/dismiss` (`{signal_id}`) records `ignored` so
the framework's two-ignore suppression applies. The observation and learning
card render at every push level; the ambient line and suggestions need
`Initiation.BOARD` (levels 3-5); the learning card additionally needs `journal`
consent and hides at zero evidence. Only `CoachingSignalState` is written (plus
the `coaching` Effect); the coach never creates, moves or merges a task.

## Gotchas

- Selection is a read-plus-persist: it inserts the candidate state rows but does
  **not** mark the winner raised. Call `record_signal_raised` after delivering.
- One signal per turn is the invariant; nothing here writes a bell item or a
  prompt. Delivery tiers are computed in `delivery.py`; their surfaces are
  #179/#183/#186.
- A due signal whose `sample_size` fell below its detector minimum stops being
  raised without any cleanup — reads recompute from data every turn.
- Consent is enforced inside each read with `settings.service.may_read`; the
  reason-mix and free-block reads use the `calendar_timetable` family (planner
  structure, the timetable and the day plan) and the sleep-deviation read needs
  **both** `activity_health` (off by default) and `calendar_timetable`. The
  health-context read (#187) needs **both** `activity_health` and `cycle` (both
  off by default) plus `calendar_timetable` for the misses. Switching a family
  off stops new reads and deletes nothing.

## Tests

- `backend/tests/domains/test_coaching_signals.py`.
- `backend/tests/domains/test_coaching_task_stale.py` (#222: thresholds, real
  days/move counts, digest tier, owner scoping).
- `backend/tests/domains/test_coaching_board_observe.py` (#222: one
  observation + `more`, cooldown to the next candidate, push-level and consent
  gates, deterministic ambient/suggestions, learning card, dismiss/two-ignore,
  no task/notification/conversation writes).
- `backend/tests/domains/test_coaching_delivery.py` (tiers, decay, no-push,
  no-interrupt, no writes).
- `backend/tests/domains/test_coaching_check_backs.py` (#183: overdue-task
  staging only, one per day and idempotent across calls, pending cap, two
  ignores → suppression, skip without touching the task, no notification/message
  writes, delivery events for sent/opened/ignored/skipped).
- `backend/tests/test_conversation_coaching_seed.py` (the `opened` event on the
  seed route, plus the #179 seed contract).
- `backend/tests/domains/test_coaching_digest.py` (cap, digest tier only,
  idempotence, carry-once, eight reasons, owner scoping, no notifications).
- `backend/tests/test_coaching_digest_routes.py` (GET/POST, 400/404).
- `backend/tests/domains/test_coaching_reasons.py` (closed enum, legacy mapping,
  mix thresholds, consent, framework integration).
- `backend/tests/domains/test_coaching_free_block_signal.py` (#197: declared
  free time only, local window wording, degraded calendar silence, consent).
- `backend/tests/domains/test_coaching_sleep_deviation.py` (#198: 3-of-5
  threshold, both consent families, missing declared window, framework).
- `backend/tests/domains/test_coaching_health_context.py` (#187: period overlap
  and short-sleep clusters, the question shape, no plan/disposition write,
  consent-off reads nothing, owner scoping, framework selection).
- `backend/tests/test_coaching_api.py` (the #203 day-line snapshot, its
  semantic segments, `date` pass-through and device-token auth; the day review,
  dispositions with a move destination and the legacy no-destination shape,
  optional drop reason, the drop recurrence scope and its validation,
  `resolution_day`/`destination` in the responses, 400 validation, and the
  check-back skip route).
- `backend/tests/domains/test_coaching_first_run.py` (threshold, zero data,
  consent/push gates, local-time evidence).
- `backend/tests/domains/test_first_run_bell.py` (one-time staging, bell seams,
  hide-at-zero, approve seeding).
- `backend/tests/domains/test_coaching_day_loop.py` (dispositions, owner scoping,
  reasons (optional, still validated when given), the eight-value enum, the
  owning-service writes, the #207 move matrix — one-off/recurring
  `this|following|all`, task date/time and backlog, legacy moved without a
  destination — the #223 drop matrix (optional reason; recurrence
  `this|following|all`), day-scoped resolution, done-on-missed, drop-task, move
  idempotence, no auto-miss sweep and plan-vs-actual arithmetic; the retired
  day-close signal has no tests because it has no detector).
- `backend/tests/domains/test_coaching_disposition_migration.py` (#207: both new
  columns, the `date(resolved_at)` backfill and a clean downgrade on a scratch
  DB).
- `backend/tests/domains/test_coaching_day_line.py` (counts, semantic segments,
  free window, hide at zero, no question).
- `backend/tests/domains/test_coaching_weekly_review.py` (#188: counts not a
  score, pattern sample size, step order, exactly one series and contract, retry
  idempotence, owner scoping, empty week).
- `backend/tests/test_capabilities_coaching_day.py` (`coaching.review_day`,
  `coaching.disposition`, `coaching.plan_vs_actual`, routing, the view entry,
  `context.today`).
- `backend/tests/test_capabilities_coaching_review.py` (`coaching.review_week`
  read/advance, routing, the four-step completion).
- `backend/tests/domains/test_journal_mining.py` (three-way split, one candidate
  per entry, marker/no-op, edited re-mine, extractor dedupe, batch isolation,
  consent).
- `backend/tests/test_journal_intent_text.py` (the deterministic sentence and
  due-date parser journal mining reuses).
- `backend/tests/domains/test_coach_methods.py` (catalogue, defaults, switch-off,
  core rules fixed, deterministic prose).
- `backend/tests/test_capabilities_coaching_methods.py` (`coaching.methods`
  read capability and the settings seam).
- `backend/tests/test_capabilities_coaching.py` (capabilities + routing on
  "I'll run Tuesday and Thursday").

## References

- Issues #173 (framework), #177 (delivery policy), #178 (reason taxonomy), #180
  (first observation), #181 (journal mining), #182 (day loop), #183 (check-back
  delivery, retargeted to overdue tasks), #184 (CoachMethod), #185 (daily
  summary), #186 (daily digest), #187 (health and period context), #188 (weekly
  review + WOOP), #195/#197/#198 (detectors), #199/#203 (day line),
  #206/#207/#208/#209/#210 (moment-of-truth check-in, real Move, day-scoped
  dispositions, retired day-close signal); epic #164.
  The commitment object (#176) and its promises/calibration surfaces (#189,
  #193) were deleted in the task-only redesign.
- Design record `.scratch/coaching/HANDOFF.md` §5.5, §5.6, §5.7, §5.8, §5.11,
  §5.12, §5.13, §16 (Rulings 1, 2, 3, 9, 17, 20–22), §12 B2/I6/I8/I12.
- ADR-0008 (user-local clock), ADR-0007 (effect token amendment for `coaching`).
