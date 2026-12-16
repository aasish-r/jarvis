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
timetable sleep evidence, planner items and task events, settings consent), and
that edge never reverses.

**Status:** the signal framework (#173), delivery policy (#177) and reason
taxonomy (#178) run real detectors on `SIGNAL_READS` (#195's
declared-vs-inferred timetable gap read, #178's reason mix, #197's
free-block offer, #198's sleep deviation and #187's health/period context).
#180 ships the first coaching contact as a bell `coaching_offer`. #183 ships
the check-back half of Slice 1, retargeted from the deleted commitment object
to an **overdue task**: opening the bell item seeds the conversation, and
`coaching_delivery_events` records sent/opened/ignored/skipped. The day loop
ships in #182 and was simplified twice: ADR-0034 made the gesture the record,
and ADR-0035 deleted the disposition layer entirely — reasons live on the item
(a cancelled block's `cancellation_reason`, a skipped task's event reason), the
outcome vocabulary is `done | dropped`, and a move is an ordinary plan edit.
The plan-vs-actual read, `GET /api/coaching/day-line` (#199) and the one
`POST /api/coaching/resolve` resolver remain. #210 retired the batch day-close
signal and card, so `SIGNAL_READS` has no day-close detector.
Journal action items are the journal reader's job, not this domain's:
#181's mining and the `coaching_candidate` bell type are deleted (ADR-0040), and
since #549 the Assistant reads the journal (ADR-0059; see the Journal README).
This domain only holds the journal page's prompts (the digest rows, below). #184 is the method contract. #186 adds
the daily digest (digest-tier signals batched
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
  (the explicit extension point, no registry), and the seven registered
  detectors: #195's `timetable_gap_read`, #178's `read_missed_reason_mix`
  (now fed by cancel/skip reasons), #197's `free_block_read`, the domain's own
  `health_context_read` (#187), #198's `sleep_deviation_read` (which injects the
  declared sleep windows from `timetable.service` so the sleep domain never
  imports the timetable domain), #222's `task_stale_read` and #557's
  `focus_pattern_read` (detectors in `focus.py`).
- `focus.py` — coaching on focus (#557): the focus pattern detectors, `focus_next`
  (the one pattern for "Next to try"), `accept_focus_next` / `carry_into_review`
  (the carry-in), `focus_change` (this week's change, before vs since) and
  `lesson_offer`. Reads mental (`reality_overlay.load_focus_facts`,
  `pause_themes.read_theme_summary`, `FocusPause`); mental never imports it. See
  *Focus coaching*.
- `focus_models.py` — the #557 response shapes (`FocusChangeOut`, `FocusNextOut`,
  `FocusPatternOut`, `PatternSource`, `FocusCount`, `LessonOfferOut`, …).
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
  fallback. A markdown-fenced JSON answer is accepted (shared `strip_json_fences`); a rejected answer is logged at warning with its traceback. Read-only: no writes at all.
- `board.py` — the board's deterministic observe read (#222/#229): at most one
  digest/quiet-tier observation (reusing the selection contract), one ambient
  line for the overcommitted day shape, up to two suggestions per destination
  section, and the `more`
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
  the §5.11 meaning/intervention copy, and the `read_missed_reason_mix`
  `SignalRead` (the name is wire-stable; it reads the reasons on cancelled
  blocks and skipped tasks).
- `service.py` — `select_signal`, `record_signal_raised`,
  `record_signal_outcome`.
- `delivery.py` — delivery policy (#177): `DeliveryTier` (`instant | digest |
  quiet`), `DeliverySurface` (`priority_bell | digest | bell`), the instant
  allowlist, `compute_delivery`/`delivery_for`, and the no-interrupt seam.
- `digest.py` — the daily digest (#186): `build_digest`, `pending_digest`,
  `answer_digest_item` (`done | dropped`, optional reason), the `DIGEST_CAP = 3`
  rule, the carry-once assembly, and the evening rule prompt's store
  (`add_rule_prompt`, `rule_prompt_for_day`, #552).
- `digest_models.py` — `CoachingDigestItem`, the persisted snapshot of one
  answerable observation in a day's digest.
- `digest_router.py` — `GET /api/coaching/digest` (Android; coach rows only),
  `GET /api/coaching/digest/prompts` and `POST /api/coaching/digest/{id}/accept`
  (the journal page's prompts, #549) and
  `POST /api/coaching/digest/{item_id}/answer` (Android Done/Dropped).
- `first_run.py` — the first-observation detector (#180): planner plan fidelity
  over the seven completed user-local days, with the consent/push gates, the
  evidence-bearing deterministic wording and the one-shot signal kind.
- Check-back staging lives in `suggestions/check_backs.py` (#183):
  `stage_due_check_backs` raises the user's one due check-back for the local day
  and marks the signal raised; `stage_due_check_backs_for_all_users` is the
  hourly job body.
- `delivery_models.py` — `CoachingDeliveryEvent` and `record_delivery_event`: the
  append-only sent/opened/answered/changed/ignored instrumentation (#183).
- `day_items.py` — the read-only day loop (#182/ADR-0035): `DayItem`
  (`ref_type`, `ref_id`, `title`, `status`, `minutes`, `reason`),
  `list_day_items` (cancelled blocks and skipped tasks included, reason read
  from the item), `unresolved_day_items` (planned/open only, the phone's
  actionable list) and `plan_vs_actual`.
- `resolve.py` — the one resolver behind `POST /api/coaching/resolve`:
  `done | dropped`, an optional eight-value reason, owner scoping and the
  optional day assertion; it writes through the planner/tasks services and
  stores nothing of its own.
- `day_line.py` — the server-composed day line (#199): one quiet sentence, its
  semantically labelled segments (`done`/`dropped`/`free`), or `None` at zero.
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
- `methods.py` — the coach's method as data (#184): `CoachMethod`,
  `COACH_METHODS`, the fixed `CORE_RULES`, `enabled_methods`,
  `method_is_enabled`, `describe_enabled_methods`.
- `models.py` — `CoachingSignalState`.
- `health_context.py` — the `health_context` detector (#187): period overlap and
  short-sleep clusters among the last drops (cancelled blocks), asked as one
  question, gated on both off-by-default health families.

## Reason taxonomy (#178)

The closed eight-reason vocabulary is `no-cue`, `capacity`, `too-hard`,
`unclear`, `avoidance`, `no-longer-matters`, `context-changed`, `replaced`
(§5.11). The reason is stored on the item itself (ADR-0035): a cancelled
block's `time_blocks.cancellation_reason`, a skipped task's `task_events`
reason. There is no stored vocabulary to translate at a read boundary.

`read_missed_reason_mix` returns at most one pattern signal: the dominant reason
across the last 8 classified dropped items, stated with its occurrence count
(Ruling 3 — no calendar window), fired when at least 5 are classified and the
dominant reason reaches 60% of them. It reads cancelled blocks and skipped task
events under the `calendar_timetable` consent family. The signal kind stays
`missed_reason_mix` because it is wire-stable, even though the storage it reads
changed.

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
`record_signal_outcome` records `ignored | answered | done | dropped`, and two
consecutive `ignored` outcomes set `suppressed_until`.

## First observation (#180)

Ruling 15: the coach introduces itself by noticing something true, not with an
onboarding screen. `first_run.first_observation(db, user_id, *, today=None)`
returns one `Signal` (`kind="first_observation"`, pattern priority, ref-less) or
`None`:

- **Data:** the user's own planner history — `focus`/`task` blocks with status
  `done | cancelled` over the **seven completed user-local days** before today
  (ADR-0008 clock). No journal, health, sleep, cycle or calendar-title data.
  Since ADR-0035 a block that did not happen is cancelled, not a stored miss.
- **Grounded:** at least `FIRST_OBSERVATION_MIN_BLOCKS = 3` finished blocks **and**
  at least one cancellation; the statement states the counts and, when ≥2
  cancellations started at local hour ≥14, names that time-of-day evidence.
  Weeks with nothing cancelled are silent.
- **Gates:** the `calendar_timetable` consent family (#171) is on, and the push
  level allows `Initiation.REFLECTION` (level ≥2, #170). Level 1 means no first
  contact. Zero data, below threshold, consent off and errors all stay silent.
- **One-shot:** staging it (in `suggestions/first_run.py`) writes the existing
  `CoachingSignalState` row (`kind="first_observation"`, ref-less) via
  `record_signal_raised`; the bell `coaching_offer` is the user-visible audit.
  No migration.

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
  `done | dropped` outcome and an optional one of the eight reasons, stores the
  item as `answered` with `answer_reason`, and records the matching signal
  outcome (`done`, `dropped`). A bad status or reason is a `ValueError`
  (HTTP 400); moving is a plan edit, not an answer.
- **HTTP.** `GET /api/coaching/digest?date=YYYY-MM-DD` returns
  `{date, items, cap}` and assembles the day if it is missing;
  `POST /api/coaching/digest/{item_id}/answer` takes `{status, reason}` and
  returns the item. Another user's item is indistinguishable from a missing one
  (404).
- **Journal prompts (#549, ADR-0059).** The same rows are the journal page's
  prompts. `GET /api/coaching/digest/prompts?date=` lists up to three coach prompts
  then the journal reader's (`source = journal`), only `pending` ones, with no
  status or carry date; each `question` stands alone (task_stale names the task:
  “Renew passport” has waited 55 days. Still want it?; other signals read as
  statement + question). `POST /api/coaching/digest/{id}/accept` marks it `accepted`
  and returns the "Jarvis asked" line (`journal/asked_lines.py`); a used prompt is
  409. A pending prompt of either source is carried once to the next day (its
  source kept), then expires; when today already holds the same
  `(kind, ref_type, ref_id)` key (the reader asked the same question again
  before the day was built) yesterday's just expires, so the unique key never
  fails the build. Journal-source rows added before the day is built do not stop
  the coach prompts being assembled, and a day with no coach signal and nothing
  carried still lists them. The Android Done/Dropped
  `answer` endpoint is unchanged, and so are the Android reads:
  `GET /api/coaching/digest` and the device `GET /api/coaching/device/today`
  digest return only `source = coach` rows in the statuses the phone knows
  (`pending | answered | expired`, `digest.coach_digest`), never a
  journal-source, `accepted` or `retired` row. The weekly, monthly and daily reflection
  prompts (`ai/prompts.py`) split entries into the owner's lines and
  `jarvis_asked` {question, answer} pairs and forbid quoting a question as the
  owner's words.
- **Orchestration.** `app/ai/coaching_digest.py` is the only module that imports
  both domains: `generate_daily_with_digest` builds the digest, keeps the same
  `coach_digest` list the digest API returns, then calls the existing
  daily-reflection generator with that frozen payload, so the narrative and the
  answerable list cannot drift. Journal prompts and `accepted` / `retired` rows
  are not narrated as digest items: a tapped prompt already sits in the entry as
  a "Jarvis asked" line, which the reflection prompt reads as Jarvis's question.
  No notification rows are written.
- **Evening rule check (#552, AC13).** Compliance with the owner's rules lives in
  the journal, not the Planner. Before the summary is written,
  `generate_daily_with_digest` calls `raise_rule_prompt`, which runs
  `app/ai/rule_check.py`: it reads the active Planning **rule** memories that
  apply today (no weekdays means every day), lays them beside the day's blocks
  (cancelled included), calendar events and focus minutes, and makes **one**
  model call (an `LLMTask`, `RuleCheckResult {broken_rule_id, fact}`). No rule
  applies today means no call. The model names at most one broken rule and the
  fact that broke it; an unknown id or an empty fact counts as nothing, and a
  failed call raises nothing. A break becomes one coach-source `pending` row,
  `kind = rule_broken`, `ref_type = memory`, `ref_id` the rule's id, worded
  deterministically: “You had a 9:00 call; your rule says “No meetings before
  10”.” + “Worth keeping the rule?”. A day every rule held raises nothing. The
  check runs only while the day's summary is missing and skips a day that already
  holds its rule prompt, so a re-run makes no second call and adds no second
  prompt. The rule prompt sits **beside** the cap: it never marks the day built
  (`_marks_built`), it does not use a signal's slot, and `journal_prompts` lists
  it first, then up to three signal prompts, then the journal reader's. It
  carries once like any pending prompt. The daily summary narrates it, and the
  Android digest shows it like any coach item.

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
`done`, the cancel writes `dropped`. There is no machine guess, no stored
`missed`, and no disposition record (ADR-0034/ADR-0035) — the outcome and the
reason live on the item the user acted on:

- a block's own `status` is the outcome; a cancelled block is a drop and its
  `cancellation_reason` is why;
- a task's own `status` is the outcome; a skipped task's reason is its latest
  `skipped` task-event row.

- **One ask, at the end of the slot.** A planned focus block that ends without
  a gesture gets exactly one push at `ends_at + 10 min` (`focus_checkin`, #209)
  that deep-links to
  `/planner?slot_id=<id>&action=resolve` and scrolls to and highlights the
  block, where its own tick/cancel controls are the resolution. `in_progress`
  blocks, done/cancelled blocks, all-day tasks and users with push off get none.
  There is no all-items batch surface and no next-day ask: #210 retired the
  day-close signal and card, so no detector can re-introduce batch
  reconciliation.
- **Day items.** `day_items.list_day_items(db, user_id, day)` returns the local
  day's focus blocks (cancelled included, so drops are visible) and tasks
  with `scheduled_date = day` (soft-deleted rows excluded, skipped rows kept),
  each as `{ref_type, ref_id, title, status, minutes?, reason?}` with
  `status ∈ planned | done | dropped | open`. There is no nested disposition,
  no `resolution_day` and no `destination`.
- **Actionable vs review.** `day_items.unresolved_day_items` returns only
  planned/open items: `GET /api/coaching/device/today` returns exactly that list
  (the phone treats it as actionable). `GET /api/coaching/day` returns every
  item, including done and dropped ones, so the drop count and the reasons are
  visible. The JSON shape is the same `DayItemOut` in both.
- **`resolve.py` (the one resolver).** `POST /api/coaching/resolve`
  (`{ref_type?, ref_id, outcome: done|dropped, reason?, day?}`) is the API the
  Android cards and the Assistant use; it is not a workflow the web surfaces.
  `done` → `planner.complete_slot` (or `finish_focus_session` for a running
  focus session) / `tasks.complete_task`; `dropped` → `planner.cancel_slot` with
  the reason (scope `this`) / `tasks.skip_task` with the reason. It validates
  owner scoping and the optional day assertion, records the reason only on the
  item, and returns the item's final status/reason plus `next_step` and the day
  line. Re-applying the same outcome is a no-op.
- **Web cancel.** The block's X opens the compact cancel popover, which writes
  `POST /api/planner/slots/{id}/cancel` `{reason?, scope}` — `this` cancels the
  occurrence, `following`/`all` cancel it and end/delete the series through the
  planner's `end_series_from`. The Assistant drops a block with
  `planner.cancel_slot`.
- **A deleted block is not an item (ADR-0064).** `DELETE /api/planner/slots/{id}`
  (and `planner.delete_slot`) removes a slot that should never have existed. It
  is not a drop: it never appears in `list_day_items`, the day line,
  plan-vs-actual, the reasons or the weekly counts, `day_item_for_ref` and the
  resolver treat its id as not found, and focus history ignores it.
- **`plan_vs_actual(...)`** reports planned minutes (non-cancelled blocks that
  day) and **away** minutes: cached calendar busy time overlapping those blocks.
  It never reads focus ratings or attention telemetry and its label never claims
  focus, productivity or distraction. An unknown/stale calendar contributes
  zero, never a guessed number.
- **No automated resolution.** Unfinished items stay unresolved until the user
  says what happened; nothing flips a live block on a timer.

The day-line read (#199) composes one quiet sentence from the day's own items —
`done` and `dropped` counts plus the timetable's largest free window
("2 done · 1 dropped · free 15:00–17:00"). It is not a signal and not the
digest: no question, no advice, no signal-state write, and it hides entirely
when there is nothing true to say. The line travels with its own segments
(`done` / `dropped` / `free`), and `/api/coaching/day-line` (shared surface
module) returns the same `{date, as_of, line, segments, zero}` snapshot to web
and Android; `date` defaults to the user's local today and the Journal passes
the day it is showing (#203). The web home idle pane is not a day-line surface.

## Weekly review (#188)

Slice 3 is a **rewrite of the weekly surface**, not a second review. The review
is four steps and stops; step 5 means complete. There is no milestone rung and
no fifth WOOP turn (Ruling 2).

| Step | What the user sees | What the server does |
| --- | --- | --- |
| 1 | planned / done / dropped / open | counts only — never a score, rate or target |
| 2 | one pattern, stated with its sample size | computed once from the week's own records, or a focus pattern (#557) |
| 3 | one change | requires a non-empty sentence; a focus pattern suggests one (`suggested_change`), never chosen for the owner |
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
  item from its own outcome: `done` stays done, a cancelled block/skipped task
  is `dropped`, everything else is open. `plan_vs_actual`'s done-count and this
  read agree because both use the item's status.
- **Pattern.** Prefers the closed reason mix among the week's dropped items
  (≥2 items with a reason, dominant ≥2), then the weekday the unfinished items
  fell on (≥2), then the plain done-of-planned count. Every branch states its
  occurrence count; an empty week says "nothing was planned" with sample size 0.
  No calendar window and no percentage (Ruling 3). Since #557 a reason pattern
  still wins, but otherwise the review may pick a **focus pattern** on its own:
  the first in the one-signal rule's selection order as of the end of the reviewed
  week (raise state ignored; read-only). A
  pattern the owner carried in from the Focus page always takes step 2. The
  stored `pattern` keeps its `source` (kind + measure; planning patterns are
  `reason`/`planning` with `done_rate`), and a focus pattern its
  `proposed_change` and `pattern_id`.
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
  `coaching.review_week` Capability (`write`) reads the draft (creating it, because the
  user asked for the review) and optionally advances one step via `advance`.
  `frontend/src/components/WeeklyReviewCoach.tsx` answers one step at a time and
  is shown only at the weekly moment (the weekly reflection is on screen); off
  that surface it keeps only a started, unfinished review so that review can be
  resumed, and hides an untouched or finished one.
- **Writes** declare `coaching`, and the series writes also declare `dayPlan`.

## Focus coaching (#557)

Coaching reads mental, never the other way round. Everything below lives in
`focus.py` and is served by `GET /api/coaching/focus/change`,
`GET /api/coaching/focus/next` and `POST /api/coaching/focus/next/accept`
(`app/api/coaching.py`, JWT or device token).

- **Focus patterns** are Coaching Signals (`PRIORITY_PATTERN`, 14-day cooldown),
  read over the last 28 completed days and silent until the first focus block
  that was not dropped is 14 days old. Each states its sample size, has a
  minimum, proposes one change and carries a `source`:
  - *timing* (`focus_timing:focus_slot:<slot>`) — clean blocks (no in-block
    distracting open) by local start: morning < 12:00, afternoon < 17:00,
    evening. Two slots with ≥ 5 blocks each whose clean shares differ by ≥ 0.3:
    "Morning blocks clean 9 of 11; afternoon 3 of 9." Measure `clean_blocks` in
    the weaker slot.
  - *breaker app* (`focus_breaker_app:focus_app:<label>`) — of the last 6
    counted blocks, the app that broke ≥ 3 (a block's breaker is its in-block open
    with the most time inside it; work items never break a block): "Instagram
    broke 4 of your last 6 focus blocks." Measure `app_breaks`.
  - *pause theme* (`focus_pause_theme:focus_theme:<label>`) — the top "why"
    theme once the period has ≥ 10 answers and the theme ≥ 3: "17 of your 51
    answers at the pause: “not sure how to start”." Measure `theme_answers`; the
    theme's coaching `reason` travels with it, and its proposed change is the
    theme's `make_change` idea or the reason's.
  Every focus pattern sits under `calendar_timetable` (`may_use_focus`; pauses
  only happen inside focus blocks): with that consent off no focus pattern
  reaches the owner anywhere — the signal read, "Next to try", the review's step
  2, a carry-in by `pattern_id` or by theme (404 naming the setting), and a
  pattern carried in before consent was turned off (the review falls back to its
  planning pattern, with no suggested change). `focus_pattern_read` puts them on
  `SIGNAL_READS`, where the opener and the board raise them and start their
  cooldown. `/focus/next` and the review's step 2 pick one by the selection
  order alone (priority, due date, id) and ignore the raise cooldown, so "Next
  to try" never goes blank because the chat raised the same pattern; a pattern
  the owner silenced ("Not now", or ignored twice) stays off both until its
  `suppressed_until` passes. That pick is read-only: a GET (or creating a review)
  writes no `CoachingSignalState` row.
- **Carry-in.** `/focus/next/accept` takes a `pattern_id` (from "Next to try")
  or a `theme` label ("Make this next week's change" on a "why" theme; matched
  case-insensitively). A theme is matched over the period the "why" card showed
  it for (`start` + `period`, the same bounds mental's card uses, kept on the
  stored pattern as `window` so the review recounts it over the same days), else
  over the 28 days up to and including today; an explicit choice is counted straight from
  the answers when the card's 10-answer minimum is not met, so any theme the
  owner can see carries in. It stores the pattern, marked `carried`, on the
  review the owner is walked through next — `default_review_week` (last week's
  on every day but Sunday, this week's on Sunday; the same rule `review_week`
  opens with) while that review is at step 2 or earlier, otherwise the following
  week's — and returns its `week_start`; the page's chat follow-up names that
  week. If the weekly moment moves on before that review passed step 2 (carried
  on a weekday, then Sunday opens this week's review), the new review takes the
  carried pattern over from last week's. It stores nothing else: `numbers` stay unset until the review starts (`current_review`
  then stores them; a read computes them without storing). Until step 2 is
  confirmed the carried pattern is recomputed on every read, so its numbers
  are the weekly moment's, never the accept's; confirming step 2 stores them.
  The proposed change is offered as `draft.suggested_change` until step 3 is
  answered; `draft.change` is only ever the owner's stored answer, so a review
  never reports a suggestion as chosen (`WeeklyReviewCoach` pre-fills step 3
  from the suggestion; the Assistant's `review_week` view labels it one).
  404 when the pattern is no longer showing or the theme is unknown.
- **This week's change.** The contract whose `week_start` is the Monday before
  the current week (a contract's week is the reviewed week; mental's pause
  context reads it the same way). "Before" is that reviewed week; "since" runs
  from the current Monday to today. The measure is the review's focus pattern
  (`clean_blocks`, `app_breaks`, `theme_answers`) or, for a freely typed change
  (or one made from a planning pattern), `in_focus_distraction`: opens that
  started inside focus and their in-focus minutes. Counts only, e.g.
  "afternoon blocks clean: 1 of 6 before, 2 of 3 since" or "opens during focus:
  14 (95 min) in 7 days before, 3 (12 min) in 4 days since".
- **Lesson offer.** The draft for week W carries `lesson_offer` when the change
  that ran in W (the contract of W − 7) held: before is W − 7, since is W up to
  today (≥ 5 days), and the measure improved (a higher clean or done share,
  fewer breaks or theme answers, fewer opens a day with no more minutes a day).
  The offer is `For focus, this works: <behaviour>.` with the comparison as its
  quote, and it disappears once an active lesson with that text exists.
  `WeeklyReviewCoach` shows "Keep it as a lesson", which calls
  `POST /api/coaching/review/lesson` with the review's `week_start`. The server
  recomputes the offer (409 when none is on offer) and saves it through
  `memory.remember` as a Planning lesson with `source_ref` =
  `("coach_weekly_review", <review id>)`, so the Focus page's "What works for you"
  lists it as saved from the Weekly review.

## Health and period context (#187)

Ruling 17: the coach **may** read health and sleep; it may **never act on that
context without asking**. `health_context.health_context_observation(db,
user_id, *, today=None) -> Signal | None` returns at most one `health_context`
signal at pattern priority, and its only content is an observation plus a
question. It never proposes a plan change, never states how it knows, and writes
nothing (no plan, no signal state — `select_signal` owns the state row, the
delivery path owns the raise).

- **Data.** The last `DROP_SAMPLE_SIZE = 5` dropped blocks (cancelled blocks, the
  item's own outcome since ADR-0035), counted rather than windowed (Ruling 3),
  converted to user-local dates. Health context comes from the health domain's
  own reads: `period_overlap` over the drop dates (a day with a recorded period,
  never a derived cycle phase) and `sleep.read_sleep_inference` (only
  `signal_eligible` nights — #194 already excluded phone-only and
  low-confidence inference).
- **Two observations, one signal, period first.** (1) At least
  `HEALTH_CONTEXT_MINIMUM = 2` drops landed on a recorded period day
  ("2 of your last 3 drops landed on a day your period was recorded."). (2) At
  least two drops followed a signal-eligible night under
  `SHORT_SLEEP_MINUTES = 360` ("2 of your last 3 drops landed on nights with
  under 6 hours' sleep."). Both ask "is that the pattern here?" — the user
  answers, the coach does not conclude. The period observation wins when both
  are true, because it is the more specific context.
- **Consent.** Both `activity_health` and `cycle` must be on (both default off);
  reading the drops also needs `calendar_timetable`, the same family the
  reason-mix detector uses. The gates run **before** any health, sleep or
  planner query, so a switched-off family costs one settings read and nothing
  else. Switching a family off stops the read and deletes nothing.
- **Signal shape.** Ref-less (`kind="health_context"`), so one 14-day pattern
  cooldown covers the condition instead of a new identity per drop day; no
  `due_at`; `sample_size` is the real number of drops examined, so the count in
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
observation, one ambient line and up to two suggestions per destination section
(#552 removed its learning card); `POST /api/coaching/board/dismiss` (`{signal_id}`) records `ignored` so
the framework's two-ignore suppression applies. The observation renders at every
push level; the ambient line and suggestions need `Initiation.BOARD` (levels 3-5).
Only `CoachingSignalState` is written (plus
the `coaching` Effect); the coach never creates, moves or merges a task.

`trigger` is the client's user action and never changes what is true, only when
the client asks: `opened`, `card_added`, `first_cross_off`, `stale_pulled`,
`overcommitted`, and `board_changed` (a write the margin reflects landed: a
task edit or status move from the card's detail editor). The margin's suggestion
cards open the task they name by `task_id`; after such a write the client re-reads once with `board_changed` so the sections
follow the new board (a card moved to backlog leaves TODAY, a section that
empties disappears). That re-read is
still the same deterministic compose — no model call, no coach write, no task
mutation.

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
  off by default) plus `calendar_timetable` for the drops. Switching a family
  off stops new reads and deletes nothing.

## Tests

- `backend/tests/domains/test_coaching_signals.py`.
- `backend/tests/domains/test_coaching_task_stale.py` (#222: thresholds, real
  days/move counts, digest tier, owner scoping).
- `backend/tests/domains/test_coaching_board_observe.py` (#222: one
  observation + `more`, cooldown to the next candidate, push-level and consent
  gates, deterministic ambient/suggestions, dismiss/two-ignore,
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
- `backend/tests/domains/test_coaching_rule_check.py` (#552 AC13: a broken
  rule raises one prompt quoting the rule and the fact, a held day raises none,
  no applicable rule makes no call, a re-run makes no second call, a bad answer
  or failed call raises nothing, the prompt sits beside the cap).
- `backend/tests/test_coaching_digest_routes.py` (GET/POST, 400/404, the
  prompts and accept routes, Android reads coach-only with known statuses).
- `backend/tests/domains/test_coaching_reasons.py` (closed enum, mix thresholds
  over cancel/skip reasons, consent, framework integration).
- `backend/tests/domains/test_coaching_free_block_signal.py` (#197: declared
  free time only, local window wording, degraded calendar silence, consent).
- `backend/tests/domains/test_coaching_sleep_deviation.py` (#198: 3-of-5
  threshold, both consent families, missing declared window, framework).
- `backend/tests/domains/test_coaching_health_context.py` (#187: period overlap
  and short-sleep clusters among drops, the question shape, no plan write,
  consent-off reads nothing, owner scoping, framework selection).
- `backend/tests/test_coaching_api.py` (the #203 day-line snapshot, its
  semantic segments, `date` pass-through and device-token auth; the day review
  (all items) and `/device/today` (actionable only), `POST /resolve` and its
  item shape, optional reason, owner scoping/day assertion, 400 validation, and
  the check-back skip route).
- `backend/tests/domains/test_coaching_first_run.py` (threshold, zero data,
  consent/push gates, local-time evidence).
- `backend/tests/domains/test_first_run_bell.py` (one-time staging, bell seams,
  hide-at-zero, approve seeding).
- `backend/tests/domains/test_coaching_day_items.py` (day items from the item's
  own status/reason, cancelled blocks and skipped tasks visible, unresolved
  filtering, plan-vs-actual arithmetic, and the resolver: done/dropped for
  blocks and tasks, optional reason, owner scoping, day assertion, invalid
  reason/outcome, idempotence; no auto-miss sweep).
- `backend/tests/domains/test_item_reasons_migration.py` (ADR-0035: the
  missed→planned backfill, the tightened block status constraint, the dropped
  disposition table and `missed_reason` column, and a clean downgrade on a
  scratch DB).
- `backend/tests/domains/test_coaching_day_line.py` (counts, semantic segments,
  free window, hide at zero, no question).
- `backend/tests/domains/test_coaching_weekly_review.py` (#188: counts not a
  score, pattern sample size, step order, exactly one series and contract, retry
  idempotence, owner scoping, empty week; #557: step 2 picks a focus pattern
  and pre-fills step 3, a reason pattern keeps its source, the lesson offer on
  the draft and on the wire).
- `backend/tests/domains/test_coaching_focus.py` (#557: each detector with its
  minimum, the two-week gate, carry-in by pattern and by theme with numbers
  recomputed until step 2, 404/422, this week's change from a pattern and typed
  freely, the lesson offer held / not held / already saved).
- `backend/tests/test_capabilities_coaching_day.py` (`coaching.review_day`,
  `coaching.plan_vs_actual`, the view entry, `context.today`).
- `backend/tests/test_capabilities_coaching_review.py` (`coaching.review_week`
  read/advance, the four-step completion).
- `backend/tests/domains/test_coach_methods.py` (catalogue, defaults, switch-off,
  core rules fixed, deterministic prose).
- `backend/tests/test_capabilities_coaching_methods.py` (`coaching.methods`
  read capability and the settings seam).

## References

- Issues #173 (framework), #177 (delivery policy), #178 (reason taxonomy), #180
  (first observation), #182 (day loop), #183 (check-back
  delivery, retargeted to overdue tasks), #184 (CoachMethod), #185 (daily
  summary), #186 (daily digest), #187 (health and period context), #188 (weekly
  review + WOOP), #195/#197/#198 (detectors), #199/#203 (day line),
  #206/#207/#208/#209/#210 (moment-of-truth check-in, retired day-close
  signal); ADR-0034 (gesture is the record) and ADR-0035 (reasons on the item,
  no disposition layer); epic #164.
  The commitment object (#176) and its promises/calibration surfaces (#189,
  #193) were deleted in the task-only redesign; journal mining (#181) and the
  `coaching_candidate` type were deleted with ADR-0040 (journal action items are
  the extraction engine's job).
- Design record `.scratch/coaching/HANDOFF.md` §5.5, §5.6, §5.7, §5.8, §5.11,
  §5.12, §5.13, §16 (Rulings 1, 2, 3, 9, 17, 20–22), §12 B2/I6/I8/I12.
- ADR-0008 (user-local clock), ADR-0007 (effect token amendment for `coaching`).
