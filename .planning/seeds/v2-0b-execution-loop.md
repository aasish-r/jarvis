---
title: Daily Planner v2.0b — Execution & Reflection layer
trigger_condition: When v2.0a (Daily Planner — Planning Layer) ships and is in regular use.
planted_date: 2026-05-21
status: dormant — fast follow-up to v2.0a
---

# v2.0b — Daily Planner Execution & Reflection layer

## Trigger

Activate immediately after v2.0a ships. This is a **fast follow-up**, not a long-deferred seed. The reason it's split out: v2.0a + v2.0b together is 10-12 phases which exceeds healthy milestone size. Splitting protects shippability of v2.0a.

## Scope (from `docs/TRACKING.md` Phase 3.5)

- **Slot Notifications & Session Logging** — browser-notification at slot start; user picks Start / Snooze / Cancel each with optional comment. Open question: web-notification SW lifecycle, Mac native fallback.
- **End-of-Slot Check-in** — auto-prompt at slot end; "finished? 1-5 quality?" + note. Captures actual duration + completion + quality.
- **Cron / Scheduler Infrastructure** — APScheduler in-process. Jobs in `backend/app/jobs/`. Idempotent. Manual-trigger HTTP endpoints. Pre-req for Daily Retro.
- **Daily Retro** — auto-generated end-of-day recap on Today + Journal pages. LLM pass over slot events + completed tasks.
- **Auto-cron morning plan-proposal at 7am** — slipped from v2.0a (deferred 2026-05-21). v2.0a ships only a "Plan my day" user-CTA. v2.0b adds APScheduler so the Bell suggestion auto-fires daily, mirroring to Telegram. Cheap because APScheduler is already landing for slot notifications.

## Why this matters

Without v2.0b, v2.0a's planner is "I scheduled tasks to slots and now it's hands-off." The execution loop is what makes it a *coach* rather than a calendar. Slot events are also the **primary data source** for Phase 4 work (snooze mining, AI feedback loop, intelligent scheduling).

## Estimate

~5-6 phases. Standard granularity.

## Concept doc

Most concept-level decisions live in `docs/TRACKING.md` "Phase 3.5: Execution & Reflection" section. /gsd:new-milestone for v2.0b should read that section + check what data shapes v2.0a actually produced.

## Related

- Predecessor milestone: v2.0a (in flight as of 2026-05-21)
- Successor: Focus & Flow page (`.planning/seeds/focus-flow-page.md`) — depends on v2.0b's slot events + retro data
