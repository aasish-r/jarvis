---
title: Next milestone — Daily Planner (Full Phase 3 + 3.5 push)
date: 2026-05-21
context: Captured from /gsd:explore session 2026-05-21. To be read by /gsd:new-milestone immediately following.
status: ready for /gsd:new-milestone
---

# Next milestone: Daily Planner

## Why this milestone, why now

The user originally asked for deep mental-wellbeing integration (a Focus page). During exploration the path-A choice surfaced: a focus-tracking page is uselessly fluffy without a real planner underneath. *You can't measure plan adherence if there's no plan.*

The user's TRACKING.md already names this work across **Phase 3 + Phase 3.5 + (parts of) Phase 4**. So this milestone is the natural execution of an already-roadmapped chunk, not net-new scope.

**Decision (locked):** Full Phase 3 + 3.5 push — the full execution loop in one milestone.
**Decision (locked):** Read-only Google Calendar integration is included (not deferred).
**Decision (deferred to /gsd:new-milestone questioning):** Whether Phase 4 Guidelines ("4h focus / 1h personal" rules) slips in or stays in a follow-up.

## Scope candidates (for /gsd:new-milestone to formalize)

From TRACKING.md, the work-items in scope:

### Phase 3 (Active Coaching)
- **Task Manager UI** — backend exists (CRUD endpoints + actions dispatcher); UI doesn't. Likely needs a board view and a list view, with priority + scheduling.
- **Daily Planner core** — schedule tasks to time slots; pacing/rest logic; honor goals.
- **Telegram Bot day-replan confirmations** — mirror existing patterns in `domains/telegram/inbound_*`. Inbound free-form-action extraction already works for tasks; extend to "snooze the 3pm slot" / "move my deep-work block".
- **Google Calendar (read-only)** — pull existing events as constraints. No writes. First external-API integration of its kind in the project.

### Phase 3.5 (Execution & Reflection)
- **Slot Notifications & Session Logging** — browser-notification at slot start; user picks Start / Snooze / Cancel each with optional comment. **Open question:** service-worker / background scheduling — web notifications only fire when tab/SW alive.
- **End-of-Slot Check-in** — auto-prompt at slot end, "finished? 1-5 how'd it go? optional note." Captures actual duration + completion + quality.
- **Cron / Scheduler Infrastructure** — APScheduler in-process leaning, jobs in `backend/app/jobs/`. Idempotent jobs, manual-trigger HTTP endpoints. Pre-req for Daily Retro and Phase 4 mining.
- **Daily Retro** — auto-generated end-of-day recap, surfaced on Today page + Journal page right rail. LLM pass over slot events + completed tasks.

### Maybe-Phase-4
- **Guidelines** — user-declared time budgets and rules ("4h focus/day", "no meetings before 10am"). Mentioned by the user in this session as something they'd want the planner to honor. **/gsd:new-milestone should ask whether this slips into the milestone or stays a follow-up.**

## Realistic phase count

Probably **10-12 phases at standard granularity** — possibly more. This is a big milestone. /gsd:new-milestone should reconsider granularity at the questioning step. Options:

1. Stay at standard (10-12 phases) — accept the long milestone
2. Split into v2.0a (Phase 3 only) and v2.0b (Phase 3.5) — two ship milestones
3. Drop scope — defer GCal or Phase 3.5 retro/notifications to v2.1

**Recommendation:** /gsd:new-milestone should explicitly raise this with the user at scoping time. The user's "Full Phase 3 + 3.5 push" answer was informed; let them re-confirm with a phase-count estimate in front of them.

## What's already built (context for /gsd:new-milestone)

From `docs/TRACKING.md` "What's Built" tables:

- **Backend:** All domain CRUD (goals/tasks/fitness/nutrition/sleep/mental/events/wellbeing). Tasks has full action dispatcher (comment/complete/skip/defer/schedule). Telegram inbound has reply path + free-form action + photo ingest. Suggestions pipeline + bell + materializers. Weekly summary. Journal autosave. AI extraction.
- **Frontend:** Login/Today/Journal/Goals/Progress/WeeklySummary/Settings/Tasks/Fitness pages. Companion rail with 10 widgets. Bell dropdown. Date strip. Comments inline thread. Design system (paper.design-aligned).

Notable: **Tasks page exists in frontend, but Task Manager UI for prioritization + scheduling + day-planning views does not yet exist.** /gsd:new-milestone should verify this assumption against the live code during research.

## Next-next milestone (after this one)

**Focus & Flow page** — see `.planning/notes/focus-page-concept.md`. Reads planner data + retro + (maybe) Guidelines adherence. The concept is fully scoped; it just needs the prerequisite milestone to land first.

## TRACKING.md is the forward-roadmap source of truth

`.planning/ROADMAP.md` lags TRACKING.md significantly. **Decision (this session):** don't reconcile yet — too much scope creep on top of an already-large planner milestone. /gsd:new-milestone reads TRACKING.md as background. Reconcile after the planner milestone closes (see `.planning/notes/tracking-md-planning-fork.md`).

## Conversation pointer

Captured from /gsd:explore session 2026-05-21 that pivoted mid-conversation from a Focus page to a Daily Planner milestone. The user provided TRACKING.md mid-session which already had this work named.
