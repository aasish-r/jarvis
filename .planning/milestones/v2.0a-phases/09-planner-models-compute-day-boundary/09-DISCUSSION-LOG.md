# Phase 9: Planner Models + compute_day Boundary — Discussion Log

**Phase:** 9 — Planner Models + compute_day Boundary
**Discussion date:** 2026-05-25
**Areas discussed:** DayPlan shape, time_blocks enums, Task↔block mirror semantics, Guidelines progress shape

This log captures the question-by-question flow of the discussion. The canonical decisions live in `09-CONTEXT.md` — this file is for human reference (audit, retrospective). Downstream agents (researcher, planner, executor) should NOT read this file.

---

## Area 1: DayPlan shape

### Q1.1: How should DayPlan structure the day — flat merged timeline, or separated arrays?

**Options presented:**
- **Separated arrays (Recommended)** — `DayPlan = {date, scheduled_blocks, gcal_events, unscheduled_tasks, guidelines}`. Mirrors `wellbeing.summary()`. Each consumer picks what it needs.
- Flat merged timeline — single `items: [TimelineItem]` with `kind` discriminator.
- Hybrid: timeline + sidebars — pre-merged timeline for blocks+gcal, separate unscheduled and guidelines.

**Selected:** Separated arrays.

### Q1.2: What does each scheduled_blocks item carry — just the time_blocks row, or join in task data?

**Options presented:**
- **Joined: block + linked task summary (Recommended)** — eager-load tasks, avoids N+1.
- Raw block only — task_id reference; consumer resolves.
- Joined + GCal cross-link annotation — pre-computed `conflicts_with: [gcal_event_id]`.

**Selected:** Joined block + linked task summary.

### Q1.3: What does `unscheduled_tasks` include — only today's pending tasks, or a broader pool?

**Options presented:**
- **Pending tasks scheduled_date IS NULL (Recommended)** — pending/confirmed, completed_at NULL, scheduled_date NULL.
- Pending + scheduled-for-today not yet in a block.
- Pending + due_date<=today + overdue.
- You decide.

**Selected:** Pending + `scheduled_date IS NULL`.

### Q1.4: Should compute_day return as TypedDict / Pydantic model / plain dict?

**Options presented:**
- **Pydantic BaseModel (Recommended)** — boundary validation, FastAPI response_model, JSON serialization for free.
- Plain dict — matches wellbeing.summary precedent.
- TypedDict — static typing, runtime dict.

**Selected:** Pydantic BaseModel. *(Diverges from wellbeing.summary's plain-dict precedent on purpose — boundary feeds 4 distinct consumers; validation catches drift early.)*

---

## Area 2: time_blocks enums

### Q2.1: What `block_type` values does v2.0a need?

**Options presented:**
- **task | focus | break | personal (Recommended)** — covers Phase 11 needs without inventing categories.
- task only — minimal v2.0a; Phase 11 must materialize synthetic tasks for focus blocks.
- task + focus only.
- You decide.

**Selected:** task | focus | break | personal.

### Q2.2: What `source` values does v2.0a need?

**Options presented:**
- **manual | ai | telegram (Recommended)** — clean attribution for weekly summary + audit.
- manual | ai — Telegram replans flip source.
- manual | ai_proposed | ai_accepted | telegram — over-granular.

**Selected:** manual | ai | telegram.

### Q2.3: What `status` values does v2.0a need?

**Options presented (initial):**
- planned | completed | cancelled (Recommended) — minimal surface.
- planned | in_progress | completed | cancelled — full lifecycle.
- active | done | cancelled.

**Initially selected:** planned | in_progress | completed | cancelled. *(Subsequently revised — see Area 3 reframing below.)*

### Q2.4: Should the enums be Python Enums / Literal types / plain TEXT in DB?

**Options presented:**
- **TEXT in DB + Pydantic Literal at boundary (Recommended)** — additive without migration; mirrors `guidelines.kind`.
- Python Enum + SQL CHECK — friction on enum extensions.
- Plain TEXT, no boundary validation.

**Selected:** TEXT in DB + Pydantic Literal at boundary.

---

## Area 3: Task↔block mirror semantics (heavy reframing)

### Q3.1 (initial): When a user schedules a task into a time slot, who owns the source-of-truth time?

**User answer (free text):** *"We still need tasks time for reminders etc. Also recurring events etc. Use the task scheduled date and time to help plan the day. Also since a task can be overdue the time block would be source of truth on when a task is done."*

**Reframed model:** `task.scheduled_time` = user **intent** (reminders, recurring anchor); `time_blocks.starts_at` = **committed reservation**. Two distinct concepts.

### Q3.2: With those caveats, still go with 'schedule_slot writes both', and how to handle the board-view edit conflict?

**User answer (free text):** Asked clarifying question — *"Is there anything I need to be careful about in this approach?"*

**Caveats explained inline:** recurring tasks, AI-proposed-not-persisted, completion drift, deletion semantics, Telegram replan, board-view edit drift.

### Q3.3 (deeper reframing): Status enum revision — slots are reservations, not work-states.

**User answer (free text):** *"If work in a slot was cancelled or marked done or whatever and this slot has nothing planned it can go back to free time representation. Does not need to be as a slot anymore. Also a slot need not just hold 1 task. It can hold multiple too. Eg: 2 tasks which can be executed in parallel."*

**Two new constraints surfaced:**
1. Empty + nothing-planned slots → free time (don't linger).
2. Slots are M:N with tasks — single-FK is wrong.

### Q3.4: M:N modeling — junction / JSON / single-FK?

**Options presented:**
- **Junction table `time_block_tasks` (Recommended)** — standard relational M:N.
- JSON `task_ids: list[str]` column — SQLite substring trap.
- Keep task_id as single FK; M:N becomes future work.

**Selected:** Junction table.

### Q3.5: Auto-free for empty task slots — soft-cancel / hard-delete / manual?

**User answer (free text):** *"Do we need to delete empty slots? Like if a task is done sooner do we need to delete the slot? Can't we do better?"*

### Q3.6 (reframed by Claude): Persist slots forever; free time is derived.

**Options presented:**
- **Persist + derive free time (Recommended)** — slots immutable historical records; status ∈ {planned, cancelled}; `freed_at` derived from `task.completed_at`.
- Persist + soft/hard delete dual paths.
- Persist forever; only soft-cancel API.

**Selected:** Persist + derive free time. *(This also revised Q2.3's status enum from {planned, in_progress, completed, cancelled} down to {planned, cancelled}.)*

### Q3.7: When schedule_slot puts a task into a slot, what does it write to tasks?

**User answer (free text):** *"Yeah this makes sense. Maybe we don't even need to show a scheduled task if it is not slotted for today but let's think more on this later."*

**Interpreted as:** Date follows slot, time stays as user intent (option A). Deferred follow-up: should board view hide tasks scheduled-but-not-slotted? — Phase 10 concern.

### Q3.8: Should Phase 9 land `has_committed_block(user_id, task_id) → bool`?

**Options presented:**
- **Yes — land it now (Recommended)** — Phase 10 wires it into board-view InlineEdit lock.
- No — Phase 10 builds when needed.
- Different approach — allow drift.

**Selected:** Yes, land it in Phase 9.

---

## Area 4: Guidelines progress shape

### Q4.1: What shape should `guidelines: list[GuidelineProgress]` take in DayPlan?

**Options presented:**
- **Per-guideline progress + violation list (Recommended)** — unified shape per guideline, both consumers read same.
- Two flat arrays: budgets + violations — couples API to UI layout.
- compute_day surfaces raw Guidelines + a `evaluate_guidelines` helper — two-step API.

**Selected:** Per-guideline progress + violation list.

### Q4.2: How is `current_minutes` for time_budget guidelines computed?

**Options presented:**
- Sum durations of slots whose linked tasks have matching effort_category (Recommended).
- Sum task estimated_minutes for tasks with matching category.
- Both sums + return whichever is larger.

**User answer (free text):** *"Again. I don't think we need to mix slots with type of tasks in them. Eg: I want to do office work for 4 hours a day. I might not even have tasks created. I might be just doing random housekeeping work."*

**Reframed:** time_blocks needs its own `effort_category` column. Budget progress = slot-level sum, no task join.

### Q4.3 (reframed): How should slots carry their budget-counting category?

**Options presented:**
- **Add `effort_category` to time_blocks (Recommended)** — reuses Phase 7 enum; NULL = doesn't count.
- Replace block_type with effort_category + special values.
- Keep block_type only; lossy mapping.

**Selected:** Add `effort_category` to time_blocks.

### Q4.4: Should compute_day evaluate weekly time_budgets too?

**Options presented:**
- Daily period in compute_day; weekly noted but pulled at week-view (Recommended).
- Daily + weekly both in compute_day; weekly carries week-to-date sum.
- Daily only; weekly entirely deferred to v2.0b.

**User answer (free text):** *"Daily plan should be aware of weekly goals. This much I'm clear about. If you have any ideas we can discuss more. If grilling me will help we can do that too."*

**Claude's grilling:** Three mental models — info-only / LLM signal / validator enforcement. Sub-questions: pace expectation, hard weekly enforcement, daily-vs-weekly scope, conservative move.

**User reply:** *"2. Use it as signal. If it's something like user being behind on work it should schedule more but if it's something like exercise user won't do more to compensate earlier days mostly. If it's calories it can still be used to compensate somehow. user is 3h behind weekly exercise pace — try to fit a session today — Do this? If user wants to exercise 3 days a week and if the future days can't accommodate it then it should be included in today's plan right? — Not really necessary at this stage maybe but this is my thought process."*

**Locked:** AI uses weekly progress as signal, not constraint. Compensation behavior is category-dependent (deferred metadata). LLM look-ahead for "must-fit-today-because-future-blocked" is Phase 11 concern.

### Q4.5 (reframed): How should compute_day surface weekly Guidelines?

**Options presented:**
- **Include weekly time_budgets with week-to-date sum + elapsed days (Recommended)** — raw numbers, no pace label.
- Include weekly + computed pace_status — bakes opinion into boundary.
- Include weekly raw numbers; consumers compute pace.

**Selected:** Include with week-to-date sum + elapsed days; weekly is_hard treated as soft for v2.0a.

### Q4.6: What does compute_day check rule guidelines against?

**Options presented:**
- **GCal events + scheduled time_blocks (Recommended)** — user can break their own rules.
- GCal events only — user-scheduled is intentional.
- Configurable per guideline (`scope: gcal | all`).

**Selected:** GCal events + scheduled time_blocks.

---

## Deferred items captured

- Phase 10: Board-view InlineEdit lock on `scheduled_time` when slot exists (helper lands in Phase 9).
- Phase 10: Hide tasks scheduled for non-current day until in a slot (UX call, Phase 10's call).
- Phase 11: Per-category compensation metadata (work compensates, exercise doesn't, calories partial).
- Phase 11: LLM look-ahead "must-fit-today-because-future-blocked" reasoning.
- v2.0b: `status='in_progress'`, `status='completed'` lifecycle states (slot notifications).
- v2.0b: Weekly is_hard enforcement (when does the validator reject?).
- v2.0b: Reclaimed-time weekly summary view.
- v2.1: Recurring task slot expansion.

---

*Discussion log written: 2026-05-25*
