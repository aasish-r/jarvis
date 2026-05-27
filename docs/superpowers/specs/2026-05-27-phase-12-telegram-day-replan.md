# Phase 12: Telegram Day-Replan (Triage + Dispatcher)

**Status:** PENDING
**Milestone:** v2.0a Daily Planner — Planning Layer (carry-over)
**Requirements:** TGREPLAN-01, TGREPLAN-02, TGREPLAN-03, TGREPLAN-04, TGREPLAN-05, TGREPLAN-06
**Plans:** *none yet — run `superpowers:brainstorming` then `superpowers:writing-plans` to create one.*
**Depends on:** Phase 11 (AI Day Planner — already complete)

> **Migrated from `.planning/ROADMAP.md` Phase 12 detail block on 2026-05-27.**
> No `.planning/phases/12-*` artifacts existed — this phase was never started under the prior GSD workflow.

## Goal

User can replan their day from Telegram in free-form text — Jarvis disambiguates intent, applies the action, and confirms back.

## Success Criteria

1. A free-form Telegram message ("move my 3pm to 4", "snooze deep work", "cancel my afternoon walk") is recognized as a planner-action via the extraction triage layer, which lands in the same phase as the slot-action extractor (no fourth-peer extractor without triage).
2. Triage disambiguates between task-action, planner-action, and new-capture; ambiguous messages surface inline-keyboard disambiguation buttons mirroring existing Telegram patterns.
3. High-confidence planner-actions auto-apply and reply with a confirmation message; low-confidence planner-actions stage a pending action with inline-keyboard buttons for user confirmation.
4. Supported planner-action types in v2.0a are `move_slot`, `snooze_slot`, `cancel_slot`, `extend_slot`, `shorten_slot` — and `planner/actions.py` is the only write path (applies the action, logs to `ai_audit_logs`, updates planner state).

## Notes from Roadmap

- PITFALLS #5 (Telegram extractor collision) — triage layer MUST land in this same phase as the slot-action extractor, not as a fourth peer.
- No new web UI in this phase (Telegram inline-keyboard only).
- UI hint: no
- Needs research: no
- Estimated plans: 2

## Next Steps

1. Use `superpowers:brainstorming` to explore intent, edge cases, and design choices.
2. Use `superpowers:writing-plans` against this spec to produce `docs/superpowers/plans/<date>-phase-12-telegram-day-replan-p01.md` (and p02 if the work splits naturally).
