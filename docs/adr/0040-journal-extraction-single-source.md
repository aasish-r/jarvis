# Journal extraction is single-source, with a durable backfill backlog

## Context

The journal is a first-class capture source: an entry is extracted by the LLM `ExtractionEngine`
(triage → per-domain extractors → `SuggestionJudge` dedupe) into staged `Suggestion` rows the
user reviews in the bell. #211 made that extraction instant and duplicate-free — a debounced
per-write run over a delta snapshot, dedupe against all prior outputs, and a **today-only** nightly
sweep that retries `pending | stale | failed` for the user's current entry. It explicitly listed
"no historical backfill/cleanup" as a non-goal.

#181 added a second path beside it, on the premise that coaching owned promise extraction: a
deterministic sentence classifier (`suggestions/journal_mining.py`) turned explicit and hedged
intentions into `coaching_candidate` bell rows, with its own content-hash marker table
(`journal_mine_markers`), its own dedupe, caps, expiry, bell rank and rebuild-replay rule, and the
copy "You wrote: '…' — add this as a task?".

The 2026-10-26 production snapshot showed that arrangement failing in both directions:

- **The miner produced junk.** Its one-candidate-per-entry regex treats reflections and hedges as
  commitments; the full parallel subsystem existed to serve 4 candidate rows, only 1 of them live.
- **16 entries had never been extracted at all.** The today-only sweep only ever looks at today's
  entry, so an entry whose debounced run was missed, failed or stayed `pending` on its own day was
  never retried — the LLM extractor, the real extractor for journal action items, never saw it.

Two extractors answering the same question is the root failure. The extraction engine already
returns `task` items with high precision and recall, while the parallel heuristic duplicated that
judgment, produced candidates the extractor would never have staged, and needed reconciliation with
extraction's dedupe (the rebuild's candidate-replay rule was added for exactly that). The product
constraints are unchanged: the bell is `Suggestion` rows — one store, no second inbox — and a
capability gets more powerful by doing one job well, not by adding a second surface for it. #181's
"coaching owns promise extraction" split is the premise to overturn; #211's "no historical
backfill" non-goal left the older entries stranded.

## Decision

1. **One extractor owns journal action items.** The LLM `ExtractionEngine` is the only journal
   extractor. Delete the deterministic miner (`suggestions/journal_mining.py`) and its
   `JournalMineMarker` model (`suggestions/mining_models.py`), and delete the `coaching_candidate`
   suggestion type everywhere it appears: constant, bell rank, TTL, creator, materializer,
   validator, rebuild replay, frontend card/labels and tests. This overturns #181's "coaching owns
   promise extraction" split: one extractor now owns journal action items.
2. **A durable extraction backlog for recent misses.** A nightly per-user pass,
   `journal.service.extract_journal_backlog_for_user`, is called by `extract_journal_backlog` in
   `app/core/scheduler.py` from `_scheduled_reflections_job` at the user's local 23:00, **after**
   that day's extraction. It selects journal entries whose `extraction_status` is `pending`,
   `stale` or `failed` and whose `date` is within `journal_backlog_max_age_days` (7) of the user's
   today, newest entry date first, and re-reads each under the per-entry lock so a debounced run
   that finished it first makes the backlog skip it. **Journal history is not replayed:** an older
   entry stays unextracted, and the per-entry "Extract insights" rebuild is the explicit way to
   process it. This narrows #211's "no historical backfill" non-goal to a recent-miss backstop.
3. **Bounded per pass, isolated per entry.** At most `journal_backlog_entries_per_pass` entries (3)
   and `journal_backlog_items_per_pass` staged items (12) per user per night, so a long absence
   drains a few entries a night instead of flooding the bell; the item cap is checked between
   entries, so one unusually large entry can overshoot it. An entry stuck in `extracting` for more
   than `journal_extraction_stuck_minutes` (30) is reset to `pending` first (its `updated_at` is the
   in-flight mark), so a crashed run cannot pin it forever. Each entry commits on its own; a failure
   is logged and the pass continues. The pass returns `{entries, staged, recovered}` for the job
   log.
4. **Historical extraction is stage-only backfill.** An entry older than the user's local today is
   reconciled in **backfill mode** (`BACKFILL_MODE`); today's unextracted entry keeps the live path
   (`LIVE_MODE`), so the current day is treated exactly as before. Only `task` items whose
   `parsed_data.status` is not `done` reach staging; each is staged as an ordinary **pending**
   `task` suggestion through `create_suggestion` (not the live materialize-or-stage seam), so a
   historical run can never auto-materialize, however confident the item. Backfill never creates a
   done task and never writes non-task record types (meals, sleep, workouts, weight, mood, events,
   health, goal progress); those are materialized only by the explicit per-entry "Extract insights"
   rebuild.
5. **Old dates are dropped, not guessed away.** A `scheduled_date`/`due_date` that falls before the
   user's local today is removed from the staged item and kept as
   `parsed_data.original_scheduled_date` / `original_due_date`; the item carries
   `parsed_data.backfill = true`. Approving it creates an undated/backlog task, so a historical
   intention never arrives as an instantly-overdue task.
6. **Dedupe reuses the existing judge.** Backfill gives `SuggestionJudge` the source-scoped context:
   the entry's existing suggestions and the records/tasks already derived from that journal source,
   at any age. A pending or approved match suppresses the item — it is already in the bell or taken; a dismissed row does not veto its clean replacement. Unlike the
   live path a cross-day `similar_task` suggestion is not written. No new dedupe mechanism and no
   embedding index.
7. **No new product surface.** Backfilled items are ordinary `task` suggestions reviewed one at a
   time in the existing bell, on both clients. No new suggestion type, notification kind, screen,
   queue view or pagination.
8. **One migration.** `2026_10_26_drop_journal_mining` drops `journal_mine_markers` and marks any
   pending `coaching_candidate` rows dismissed. Pending reads already hide retired types
   (`RETIRED_SUGGESTION_TYPES`) so a not-yet-migrated database never renders one. The downgrade
   recreates the table only, not its rows: the data cleanup is not reversible, and resolved
   candidate rows remain as inert history the product no longer creates, approves or renders.
   First-run's one-shot "has the coach made contact" check still counts a historical candidate row,
   because that row means the user was contacted; nothing else reads the type.

Rejected alternatives:

- **Keep the miner as a cheap pre-filter/fast path.** It duplicates the extractor's judgment,
  produced junk candidates and hedges treated as commitments, and still needed reconciliation with
  extraction's dedupe (the rebuild replay rule). A second extractor means a second set of answers;
  the engine is already the higher-quality one.
- **Full historical backfill in one run.** All outstanding entries in a single pass would be an
  unbounded LLM burst and would dump every historical action item into the bell at once — an
  undifferentiated scroll, since pending suggestions are uncapped and non-expiring. The per-night
  caps keep the backlog reviewable.
- **Auto-materialize confident backfill items.** A historical intention may already be done, moot
  or not a task at all; the user must decide, and approving is what creates the task. Stage-only
  also keeps "no machine-guessed done task" true.
- **Keep the old date on the suggestion.** Approving a backfilled item today with a date from May
  would create an instantly-overdue task. Dropping the date (and keeping it in `parsed_data`) lets
  approval create an honest undated/backlog task.
- **A `backfill` suggestion type or a grouped backlog screen.** A second affordance for the same
  review job. The bell already reviews `task` suggestions one at a time; a new type and surface
  would be the "parallel control for an action that already exists" the product rules forbid.
- **Backfill non-task record types.** It would fabricate historical meals, sleep, workouts and
  measurements the user never confirmed. The explicit rebuild remains for deliberate
  re-extraction.
- **Leave the backlog to the today-only sweep.** That is the arrangement that stranded 16 entries:
  a `stale` or `failed` entry needs selection by status, not by date, and the user cannot be asked
  to remember which day's job was missed.

## Consequences

- **Simpler.** One extractor path for journal action items. Deleted:
  `suggestions/journal_mining.py`, `suggestions/mining_models.py` (`JournalMineMarker`),
  `app/ai/journal_intent_text.py`, the `coaching_candidate` type with its rank, TTL and signal
  kind, its creator, validator and materializer, the rebuild's quote-replay rule, the scheduler's
  mining hook, the frontend candidate card/labels, `backend/tests/domains/test_journal_mining.py`
  and `backend/tests/test_journal_intent_text.py`, and the related cases in
  `test_coaching_suggestions.py` / `test_journal.py` / `test_first_run_bell.py`. The bell keeps two
  coaching types (check-back and offer) instead of three leading ranks; the new behaviour is
  pinned by `backend/tests/domains/test_journal_backlog.py`.
- **History is not replayed.** Only entries within a 7-day window are recovered automatically; the
  months-old production backlog stays unextracted rather than being surfaced as stale suggestions.
  Recent misses (a crashed run, a deploy mid-run) drain newest-first at up to 3 entries a night, so
  the bell cannot flood.
- **Volume is bounded per night.** At most 3 extraction runs per user per night plus judge calls;
  one failure cannot abort the pass, and stuck entries self-heal after 30 minutes.
- **Today is unchanged.** Today's entry keeps the live path (auto-materialize when confident, stage
  otherwise, focus habits complete); only entries older than the user's local today are reconciled
  in backfill mode.
- **Not automatically backfilled:** non-task historical records, and any action item the extractor
  reports as already `done`. A manual "Extract insights" rebuild per entry can still materialize
  them; it is explicit, deterministic and never runs on its own.
- **The auto-materialize invariant is untouched for live extraction**, and backfill is
  review-only by construction: every historical item waits for approval.
- **The dedupe path is unchanged** ([ADR-0039](0039-show-similar-task-before-create.md)): the same
  judge, now given source-scoped context at any age, so an old entry's duplicate check is about
  that entry's own outputs rather than the user's whole history. Backfill never writes a
  `similar_task` review row; a matched duplicate is simply suppressed.
- The bell/product contract is unchanged for check-backs, offers and ordinary suggestions; pending
  candidate rows are hidden by `RETIRED_SUGGESTION_TYPES` and dismissed by the migration, and
  resolved ones are inert history no client renders.

## Status

Accepted 2026-10-26. Implemented in `journal` extraction (`extract_journal_backlog_for_user`,
`BACKFILL_MODE`), the nightly scheduler, `suggestions` (retired types hidden), the frontend bell
and Alembic revision `2026_10_26_drop_journal_mining`. Replaces #181's journal mining (closed) and
supersedes #211's "no historical backfill/cleanup" non-goal; the dedupe context stays
[ADR-0039](0039-show-similar-task-before-create.md)'s.

**Amended by [ADR-0051](0051-one-task-creation-path.md) phase B (2026-10-28):** this ADR's second
dedupe judge (`SuggestionJudge`, §6) is deleted. Backfill's source-scoped dedupe is now the
deterministic `journal/dedupe.py` policy (the entry's own suggestions and already-derived records);
the task duplicate *question* belongs to the one task-creation service and only applies when an
item materializes. The extraction engine named here (`ExtractionEngine`) is also deleted in favour
of the typed pipeline (`ai/extraction_pipeline.py` + `ai/extraction_items.py`). Backfill's
stage-only behaviour, caps, stuck-recovery, old-date dropping and the nightly sweep are unchanged.
