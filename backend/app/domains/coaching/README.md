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

**Status:** wave 1–2 foundations (#173 framework, #176 commitments, #177
delivery policy, #178 reason taxonomy, #180 first observation) with real
detectors on `SIGNAL_READS` (#195's declared-vs-inferred timetable gap read,
#178's missed-reason mix, #182's unclosed day, #186's digest batch, #197's
free-block offer, #198's sleep deviation and #187's health/period context). The
commitment object and its two model-callable Capabilities (`coaching.commit`,
`coaching.resolve`, both `always_available`) ship in #176. The first coaching
contact ships in #180: a grounded planner observation staged as a bell
`coaching_offer` by the suggestions domain. #183 adds the delivery half of
Slice 1: a due promise is staged as a `coaching_check_back` bell item by the
suggestions domain, opening it seeds the conversation, and
`coaching_delivery_events` records sent/opened/answered/changed/ignored. The day
loop ships in #182: dispositions with reasons, the plan-vs-actual read and three
routing-scoped Capabilities, plus #199's server-composed day line and its
`GET /api/coaching/day-line` route. Journal mining (#181) and the method
contract (#184) ship here too. #186 adds the daily digest: digest-tier signals
are batched into the 22:00-local daily summary and answerable one tap at a time.
#188 adds the weekly review and the behaviour contract (Slice 3), and #189 makes
the weekly summary's promises a view over open commitments. No push and no
prompt are wired here.

## Files

- `signals.py` — `Signal` value type (`kind`, priority, severity, `sample_size`,
  `minimum`, `statement`, `question`, `cooldown`, `due_at`, optional
  `ref_type`/`ref_id`), the fixed priority families and the proposed cooldowns.
- `context.py` — `CoachContext` (`db`, `user_id`, `today`, `tz`) and
  `coach_context(...)`, built through the ADR-0008 clock seam.
- `reads.py` — `SignalRead` type alias, `SIGNAL_READS: tuple[SignalRead, ...]`
  (the explicit extension point, no registry), and the six registered
  detectors: #195's `timetable_gap_read`, #178's `read_missed_reason_mix`,
  #182's `unclosed_day_read`, #197's `free_block_read`, the domain's own
  `health_context_read` (#187) and #198's `sleep_deviation_read` (which injects
  the declared sleep windows from `timetable.service` so the sleep domain never
  imports the timetable domain).
- `reasons.py` — the single reason vocabulary: `CommitmentStatus`, the closed
  eight-value `CommitmentReason`/`Reason`, `commitment_reason_from_legacy` (the
  boundary onto the planner's five stored missed reasons), the §5.11
  meaning/intervention copy, and the `read_missed_reason_mix` `SignalRead`.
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
  (`ref_type` ∈ `time_block | task | commitment`, `status` ∈
  `done | moved | dropped`, the eight-value `reason`, a nullable `note` and
  `resolved_at`).
- `dispositions.py` — the day loop (#182): `list_day_items`,
  `unresolved_day_items`, `set_disposition` and `plan_vs_actual`, with the
  `DayItem` / `PlanVsActual` value types.
- `day_loop.py` — the `day_unclosed` detector (#182): yesterday's unresolved
  count, gated by consent and the reflection push class.
- `day_line.py` — the server-composed day line (#199): one quiet sentence, its
  semantically labelled segments (`done`/`moved`/`dropped`/`free`), or `None` at
  zero.
- `review.py` — the weekly review (#188): `current_review`, `answer_step`, the
  draft value types and the step-four write (one series, one behaviour contract,
  one commitment).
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
- `models.py` — `CoachingSignalState` and `Commitment`.
- `mining_models.py` — `JournalMineMarker`, the per-entry content-hash dedupe row
  (#181); imported from the package initializer so `create_all` sees it.
- `commitments.py` — the commitment service: `create_commitment` (deduped),
  `capture_from_series`, `capture_from_task`, `resolve_commitment`,
  `resolve_from_ref`, `due_commitments`, `commitment_due_signal`.
- `health_context.py` — the `health_context` detector (#187): period overlap and
  short-sleep clusters among the last misses, asked as one question, gated on
  both off-by-default health families.
- `calibration.py` — the two calibration readouts (#193): planned-versus-measured
  task duration and stated confidence versus outcome, with the exact wrongness
  rules and no score.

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
  at local hour ≥14, names that time-of-day evidence. All-kept weeks are silent.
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
is thinking out loud, not a contract. `journal_mining.mine_entry(db, user_id,
entry, *, today=None)` classifies each sentence deterministically (no LLM) and
takes **at most one commitment and one candidate per entry**:

| Sentence | Treated as | Stored as |
| --- | --- | --- |
| "I'll run Tuesday and Thursday" | explicit commitment | `Commitment(origin="journal")` |
| "I should probably get back into running" | ambiguous intention | one bell `coaching_candidate` |
| "This week was brutal" | reflection | nothing (the coach may still offer a plan) |

- **Explicit** means a first-person future claim (`I'll`, `I will`, `I'm going
  to`, `I plan to`, `I intend to`, `I promise`). `Maybe I'll…` is deliberately a
  hedge, not a claim. The first such sentence wins; an earlier hedge does not
  outrank a later explicit promise.
- **Ambiguous** means `I should`, `I want to`, `maybe I'll`, `I've been meaning
  to`. It becomes a candidate whose body is exactly "You wrote: “…” — did you
  mean that as a promise?" (never "you promised"). The `what` stored for approval
  strips the hedge: "get back into running".
- **Reflection** is everything else, including entries with no sentences. It is
  processed and marked, but creates no promise and no candidate.
- **Provenance** is the point: a journal commitment carries `source_id` (the
  `input_sources` row), `source_quote` (the sentence) and `source_date` (the
  entry date), so the coach can say "you wrote on Tuesday…". `due_at` comes from
  the shared deterministic parser in `app/ai/commitment_text.py`; with no stated
  date the check-back is the day after the entry date (not the mining date).
- **Dedupe** has three layers. `(source_id, source_quote)` means a sentence the
  legacy extractor also saw is never a second commitment; the candidate creator
  already dedupes `(journal source, quote)` while pending; and
  `JournalMineMarker(user_id, input_source_id, content_hash)` means an unchanged
  entry is never mined twice. Editing the entry changes the hash, so only that
  entry is re-mined. The marker is the `(input_source_id, "journal_mined")` key
  for this slice; the hash lives there because `CoachingSignalState` cannot grow
  a column here. Mining deliberately writes no `CoachingSignalState` row: it is a
  capture side effect, not coach contact, so it must not suppress the #180 first
  observation.
- **Consent**: the batch pass checks the `journal` consent family once per user.
  Switching it off stops new promises and candidates and deletes nothing.
- **Batching**: `mine_pending_journals(db, *, today=None)` scans entries with
  `extraction_status` in `pending | stale | extracted`, skips entries whose
  marker already matches, commits **per entry**, and swallows/logs a failure so
  one bad entry cannot roll back the rest. It returns the number of entries
  processed. The scheduler call belongs in `core/scheduler.py` after
  `extract_journal_for_user` (Lead wires it); `journal/` imports no coaching and
  saving an entry costs nothing extra.
- **Boundary note**: `suggestions/journal_mining.py` stages the candidate through
  `suggestions.coaching.create_coaching_candidate`, the bell adapter. That is
  the one deliberate upward edge and it makes the existing `suggestions ->
  coaching` edge (candidate approval creates the commitment) bidirectional —
  reviewed with #181 and recorded in `tests/test_domain_import_graph.py`, the
  same way #179 recorded `conversation <-> suggestions`.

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
- Surfaces are wired elsewhere: bell items #179, seeded conversations #183.
  `digest`-tier signals are batched by the daily digest (#186, below). No
  delivery tier writes a notification in this wave (bell-only directive).

## Daily digest (#186)

Ruling 20, tier 2: the default home for an observation is the evening journal
moment, not an interruption. `coaching/digest.py` assembles the day's digest and
the daily summary (`daily_reflections`) persists and narrates it.

- **Only digest-tier signals.** A candidate enters the digest when
  `compute_delivery(signal, state).tier is DeliveryTier.DIGEST`. An `instant`
  signal (`commitment_due`, `schedule_collision`, `safety`) never appears — it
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
  outcome (`done → kept`, `moved`, `dropped`). A reason is required; a bad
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

Ruling 20: a due promise waits in the bell and seeds a conversation only when
the user opens it. `suggestions.check_backs.stage_due_check_backs(db, user_id, *, today=None)
-> Suggestion | None` is the whole staging rule:

1. **Due, open, unresolved.** `commitments.due_commitments` orders candidates by
   `(check_back_at, created_at)` and already excludes a resolved ref; `today`
   defaults to the user-local clock (ADR-0008).
2. **One waiting per user.** A pending, unexpired `coaching_check_back` is
   today's raise, so a second run (the hourly job re-firing, a retry) stages
   nothing. Expiry is the raise day, so tomorrow the old item is simply stale.
3. **Only the first eligible promise.** Signals the framework has silenced
   (`is_eligible`: suppression, or the one-day cooldown after a raise) are
   skipped, and the oldest remaining promise is raised.
4. **Bell only, never a push.** `delivery_for` computes the plan: `commitment_due`
   is in the instant allowlist and the directive is bell-only, so the nominal
   surface is a priority bell item. An ignored signal is demoted to the digest by
   the policy, but a check-back has no digest home (#186 does not duplicate one):
   the demotion costs it its priority, not its place (`check_back_surface`). That
   is what lets the second ignore happen and the suppression rule mean something.
5. **Deterministic bookkeeping.** A successful raise calls
   `record_signal_raised` and appends a `sent` delivery event; the pending
   coaching cap is the creator's (at most 5 items, no queue/eviction), and a
   capped run stages nothing and marks nothing.

`stage_due_check_backs_for_all_users(db, *, today=None) -> int` is the job body:
it iterates users with open commitments, commits per user and swallows/logs a
per-user failure (the `core/scheduler.py` style), returning the number of
check-backs newly staged. It is not registered by this domain; see the
`coaching_check_backs` hourly registration (minute 10) in the scheduler.

**Instrumentation.** `coaching_delivery_events` is append-only — the current
`Suggestion.status` cannot answer "how often was this ignored", because it is
overwritten as the row resolves. One row per fact:

| Event | Written by | Meaning |
| --- | --- | --- |
| `sent` | `suggestions.check_backs.stage_due_check_backs` | the check-back was staged |
| `opened` | `POST /api/conversation/coaching/check-backs/{id}/seed` | the user opened it; the question was appended to the conversation |
| `answered` | `commitments.resolve_commitment` | the promise was resolved (kept/moved/dropped) |
| `changed` | `commitments.resolve_commitment` | the answer moved or dropped the plan |
| `ignored` | `suggestions.service.dismiss_suggestion` | the bell item was dismissed while the promise was open |

All rows carry `kind="commitment_due"` and the typed ref
`ref_type="commitment"`, `ref_id=<commitment id>`, so sent → opened → answered
is one join per promise. Writes declare the `coaching` effect. Dismissing is
also fed to the framework (`record_signal_outcome(..., "ignored")`), so two
ignores set `suppressed_until = now + 30 days` and the next run stages nothing;
an answer records its terminal status (`kept`/`moved`/`dropped`), which restores
the signal's nominal tier. Dismissing a check-back whose promise is already
resolved is not an ignore.

**No interruption by construction.** Staging writes a `Suggestion`, the signal
state and one event row: zero `Notification` rows and zero conversation
messages. Opening (the seed route) is the only conversation write in the loop.

## Day loop (#182)

The auto-miss sweep flips a forgotten block to `missed`; that is planner state,
not a resolution. The day loop is the explicit negotiation on top of it:

- **One shared table.** `coaching_dispositions`, one row per
  `(user, ref_type, ref_id)`. `ref_type` is `time_block | task | commitment`,
  `status` is `done | moved | dropped`, and `reason` is always one of the eight
  (§5.11) — every outcome gets a reason, including `done`. `note` is the user's
  own words, `resolved_at` is when they closed it. A disposition is a fact about
  one resolution, not a column on the work item, so the same item can be
  resolved twice with different reasons over time.
- **`list_day_items(db, user_id, day)`** returns the local day's focus/task
  blocks, tasks with `scheduled_date = day` (soft-deleted, skipped and done rows
  handled), and commitments with `due_at = day`, each attached to its
  disposition. `unresolved_day_items` drops everything done/kept or already
  dispositioned — that list is the day loop's work.
- **`set_disposition(...)`** validates the ref belongs to the user (and to
  `day` when given), upserts the single row, and applies the outcome through the
  owning service: `done` → `planner.complete_slot` / `tasks.complete_task` /
  `resolve_commitment(kept)`; `moved | dropped` → `resolve_commitment` with the
  reason, or `planner.cancel_slot` for a still-planned block. Repeating the same
  outcome is a no-op, so the loop is idempotent. Writes declare `coaching` and
  `dayPlan:<day>`.
- **`plan_vs_actual(...)`** reports planned minutes (non-cancelled blocks that
  day) and **away** minutes: cached calendar busy time overlapping those blocks.
  It never reads focus ratings or attention telemetry and its label never claims
  focus, productivity or distraction. An unknown/stale calendar contributes
  zero, never a guessed number.
- **The sweep never dispositions.** Unfinished items stay unresolved until the
  user says what happened.

The day-line read (#199) composes one quiet sentence from the day's resolutions
and the timetable's largest free window ("2 done · 1 moved · free 15:00–17:00").
It is not a signal and not the digest: no question, no advice, no signal-state
write, and it hides entirely when there is nothing true to say. The line travels
with its own segments, and `/api/coaching/day-line` (shared surface module)
returns the same `{date, as_of, line, segments, zero}` snapshot to web and
Android; `date` defaults to the user's local today and the Journal passes the
day it is showing (#203). The web home idle pane is not a day-line surface.

## Weekly review (#188)

Slice 3 is a **rewrite of the weekly surface**, not a second review. The review
is four steps and stops; step 5 means complete. There is no milestone rung and
no fifth WOOP turn (Ruling 2).

| Step | What the user sees | What the server does |
| --- | --- | --- |
| 1 | planned / kept / moved / dropped / open | counts only — never a score, rate or target |
| 2 | one pattern, stated with its sample size | computed once from the week's own records |
| 3 | one change | requires a non-empty sentence |
| 4 | behaviour + anchor + bad-day minimum + if–then | creates one series, one contract, one promise |

- **Draft and resume.** `CoachWeeklyReview` is one row per user and completed
  week (`uq_coach_weekly_reviews_user_week`). `current_review` creates it on
  first read, defaulting to the most recently completed user-local week
  (ADR-0008); reviewing a week still in progress would move the numbers under
  the user. `step` is the only progress marker, so every answered step is
  persisted and the surface can be left and resumed. Re-answering is allowed for
  the current step and the one immediately before it (retry-safe), never a skip:
  an unknown or out-of-order step is a `ValueError` (HTTP 400).
- **Numbers.** `list_day_items` for the week's seven local days, one bucket per
  item: a disposition wins over the planner's guess (`done → kept`,
  `moved`, `dropped`), a done block/task or kept promise is kept, everything
  else is open. `plan_vs_actual`'s done-count and this read agree because both
  follow `_is_resolved`.
- **Pattern.** Prefers the closed reason mix among the week's moved/dropped
  dispositions (≥2 resolved items, dominant ≥2), then the weekday the
  unfinished items fell on (≥2), then the plain kept-of-planned count. Every
  branch states its occurrence count; an empty week says "nothing was planned"
  with sample size 0. No calendar window and no percentage (Ruling 3).
- **Behaviour is a series.** Step 4 creates an ordinary `SlotSeries` through
  `planner.create_series` — no second behaviour object — with a weekly Monday
  09:00 placeholder (the anchor text is the real cue; the user can retime the
  block), scoped to the week being set (`week_start + 7 … week_start + 13`,
  source `coaching_review`). Materialization stays the planner's lazy job.
- **The contract.** `CoachBehaviourContract` stores the three things a
  recurrence rule cannot: `anchor`, `bad_day_minimum`, `if_then`, plus
  `series_id` / `commitment_id`, keyed `(user, week, behaviour)`.
- **Exactly one promise.** Step 4 also calls `commitments.create_commitment`
  with `origin="slot"`, `ref_type="series"`, `ref_id=<series>`, `due_at` = the
  behaviour week's Sunday, `check_back_at` = the Monday after it, and
  `confidence` only when the user stated one. That is exactly when the coach
  asks about the behaviour.
- **Idempotent.** A retry of step 4 reuses the same series (title/notes update),
  the same contract row and the same open commitment. An already-resolved
  promise is left alone: a correction is not a second promise.
- **Surfaces.** `GET /api/coaching/review/current`, `POST /api/coaching/review/start`
  and `POST /api/coaching/review/answer` live in `app/api/coaching.py` and match
  `frontend/src/types/coaching.ts::WeeklyReviewDraft` exactly. The
  `coaching.review_week` Capability (`write`, routing-scoped on week / weekly /
  review / woop / behaviour / anchor) reads the draft and optionally advances one
  step via `advance`. `frontend/src/components/WeeklyReviewCoach.tsx` answers one
  step at a time.
- **Writes** declare `coaching`, and the series writes also declare `dayPlan`.

## Promises view (#189)

`weekly_summaries.promises` stopped being prompt output and became a read over
open commitments. The dependency runs one way — `weekly_summaries → coaching` —
and the helper (`commitments.open_commitments_in_week`) lives here so the edge
never reverses. Weeks from 2026-10-12 on read live commitments (open, with
`due_at` in the week or, when undated, `check_back_at` in it); older weeks keep
their frozen JSON. The weekly prompt no longer asks for promises and
`WeeklySummaryResult` no longer carries them. Full rule:
`weekly_summaries/README.md`.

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

## Calibration (#193)

Calibration is a **diagnostic**, not a score. `calibration.py` answers "how far
off was the coach?" for the two forecasts the data already contains, and states
the sample size and the exact rule beside every number. No target, no kept-rate,
no accuracy percentage, no streak.

| Read | Prediction | Measurement | Wrong when |
| --- | --- | --- | --- |
| `task_duration_forecast(db, user_id, *, since=None)` | `Task.estimated_minutes` | the task's done `TimeBlock` minutes (`starts_at` → `ends_at`) | the measured duration is **more than 50%** above or below the estimate |
| `confidence_calibration(db, user_id)` | `Commitment.confidence` (1–5, nullable) | terminal status (`kept` / `moved` / `dropped`) | stated 4–5 and not kept, or stated 1–2 and kept |

- **`CalibrationSample`** holds exactly one forecast pair (planned/measured
  minutes or confidence/kept) and the `wrong` flag computed by the rule, so
  callers never re-derive it.
- **`CalibrationReadout`** carries `forecast`, `sample_size`,
  `median_actual_over_planned` (median of measured/estimated, `None` when there
  is no ratio or no data), `wrong_count`, the `definition` text and the samples.
  The confidence readout's median is `None` — a 0 or a sentinel would be a
  fabricated number.
- **Sources and exclusions.** Tasks store no measured minutes and no start
  instant, so the done block is the measurement; multiple single-task done
  blocks are summed, a block shared by several tasks is excluded rather than
  split by guesswork, and a task needs both an estimate and a measurement to be
  a sample. `since` is an inclusive user-local completion date resolved through
  the clock seam. Confidence samples need a real self-reported value and a
  terminal status; null confidence and open promises are excluded.
- **Boundary.** The >50% test is exact fractional arithmetic, so exactly +50%
  or −50% is **not** wrong. Confidence 3 is never a contradiction.
- **Delivery.** `coaching.calibration` (`app/ai/capabilities/coaching.py`) is a
  read capability carrying both readouts, routed on `calibration`, `forecast`,
  `estimate` and `accuracy`; `GET /api/coaching/calibration?since=YYYY-MM-DD`
  returns the same two readouts to the web and the phone. Like the day-loop
  Capabilities, registering it in `build_default_registry` is a Lead merge step.
- **No migration.** Both reads use existing columns and tables.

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
- `backend/tests/domains/test_coaching_delivery.py` (tiers, decay, no-push,
  no-interrupt, no writes).
- `backend/tests/domains/test_coaching_check_backs.py` (#183: due-only staging,
  one per day and idempotent across calls, resolved promises ignored, pending
  cap, two ignores → suppression, no notification/message writes, delivery
  events for sent/answered/changed/ignored).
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
- `backend/tests/domains/test_coaching_calibration.py` (#193: median arithmetic,
  the exact ±50% boundary, both confidence contradictions, null confidence,
  open promises, shared blocks, `since`, honest empty data, owner scoping).
- `backend/tests/test_capabilities_coaching_calibration.py` (`coaching.calibration`
  declaration, both readouts, `since`, routing tokens).
- `backend/tests/test_coaching_api.py` (#193 calibration route: empty data,
  numbers, device token; the #203 day-line snapshot, its semantic segments,
  `date` pass-through and device-token auth).
- `backend/tests/domains/test_coaching_first_run.py` (threshold, zero data,
  consent/push gates, local-time evidence).
- `backend/tests/domains/test_first_run_bell.py` (one-time staging, bell seams,
  hide-at-zero, approve seeding).
- `backend/tests/domains/test_commitments.py` (object, dedupe, reason matrix,
  resolver rule, due read).
- `backend/tests/domains/test_coaching_day_loop.py` (dispositions, owner scoping,
  reasons, the eight-value enum, the owning-service writes, the sweep writing no
  disposition, plan-vs-actual arithmetic, the day-loop signal gates).
- `backend/tests/domains/test_coaching_day_line.py` (counts, semantic segments,
  free window, hide at zero, no question).
- `backend/tests/domains/test_coaching_weekly_review.py` (#188: counts not a
  score, pattern sample size, step order, exactly one series/contract/promise,
  retry idempotence, owner scoping, empty week).
- `backend/tests/domains/test_weekly_promises_view.py` (#189: open-only
  per-week view, frozen historical JSON, prompt no longer asks).
- `backend/tests/test_capabilities_coaching_day.py` (`coaching.review_day`,
  `coaching.disposition`, `coaching.plan_vs_actual`, routing, the view entry,
  `context.today`).
- `backend/tests/test_capabilities_coaching_review.py` (`coaching.review_week`
  read/advance, routing, the four-step completion).
- `backend/tests/domains/test_journal_mining.py` (three-way split, one per entry,
  marker/no-op, edited re-mine, extractor dedupe, batch isolation, consent).
- `backend/tests/domains/test_coach_methods.py` (catalogue, defaults, switch-off,
  core rules fixed, deterministic prose).
- `backend/tests/test_capabilities_coaching_methods.py` (`coaching.methods`
  read capability and the settings seam).
- `backend/tests/test_capabilities_coaching.py` (capabilities + routing on
  "I'll run Tuesday and Thursday").
- `backend/tests/test_commitment_capture.py` (deterministic turn capture).
- `backend/tests/test_coaching_capture_hooks.py` (slot-series/task capture and
  completion resolution).

## References

- Issues #173 (framework), #176 (commitments), #177 (delivery policy), #178
  (reason taxonomy), #180 (first observation), #181 (journal mining), #183
  (check-back delivery), #184 (CoachMethod), #185 (daily summary), #186 (daily
  digest), #187 (health and period context), #188 (weekly review + WOOP), #189
  (promises view), #193 (calibration); epic #164.
- Design record `.scratch/coaching/HANDOFF.md` §5.5, §5.6, §5.7, §5.8, §5.11,
  §5.12, §5.13, §16 (Rulings 1, 2, 3, 9, 17, 20–22), §12 B2/I6/I8/I12.
- ADR-0008 (user-local clock), ADR-0007 (effect token amendment for `coaching`).

## Commitment contract (#176)

One row per promise, `coaching_commitments`, captured as a side effect of
planning — never a form or an extra step.

- `origin` ∈ `conversation | journal | slot | task`; typed `ref_type`/`ref_id`
  (`task | slot | series | goal`), both-or-neither.
- `due_at` (when the promise should be true) and `check_back_at` (when the coach
  may ask) are **separate user-local dates**. Defaults: `check_back_at =
  due_at + 1 day`, or `today + 1 day` when no date was stated.
- `status` ∈ `open | kept | moved | dropped`; `reason` is required whenever the
  status is not `kept`; `replaced_by` records a `replaced` resolution;
  `confidence` is nullable 1–5 and only set when the user states it.
- Provenance: `source_message_id` (the persisted user message, via the optional
  `CapabilityContext.message_id`), plus journal `source_id`/`source_quote`/
  `source_date`.
- The signal-state columns (`last_raised_at`, `raised_count`, `last_outcome`,
  `suppressed_until`) are present from the start; the delivery path (#183)
  writes them.

Routes into it:

- **Chat, explicit** — the model calls `coaching.commit`; it is
  `always_available` because "I'll run Tuesday and Thursday" routes to `fitness`
  via "run" and would otherwise hide the coach's own tools (B3).
- **Chat, fallback** — `app/ai/commitment_capture.py::CommitmentCapture`, an
  ADR-0015 turn policy: a deterministic first-person-future sentence in the
  user's message is committed when the model did not call `coaching.commit` and
  nothing else captured the same message. No LLM, no prompt edit.
- **Slot series** — `planner.create_slot` with a repeat rule calls
  `capture_from_series` (`origin=slot`, `ref_type=series`).
- **Scheduled task** — `tasks.create`/`tasks.reschedule` with a
  `scheduled_date` calls `capture_from_task` (`origin=task`, `ref_type=task`).

The hooks live in `app/ai/capabilities/**` (the orchestration layer), so the
`coaching` domain stays a leaf: no domain imports coaching, and coaching only
reads planner/task models to answer "is the linked thing already done?".

**One resolver rule.** Completing the linked task (`tasks.complete`) or slot
(`planner.complete_slot`) calls `resolve_from_ref`, which marks the promise
`kept` — and the day loop calls the same hook after a `done` disposition, so a
promise is never left open behind a completed item. A `kept` promise carries no
reason; when the promise itself is dispositioned `moved | dropped`,
`resolve_commitment` stores the reason on the commitment and the disposition row
keeps the note. `due_commitments` also excludes a done ref defensively, so "a
resolved ref is never raised" holds even if the hook did not run.

**Dedupe.** Same `source_message_id` → one row; same still-open `(origin,
ref_type, ref_id)` → the same promise with updated dates; a resolved ref may be
promised again (new row).
