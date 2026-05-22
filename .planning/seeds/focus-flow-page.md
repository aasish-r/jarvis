---
title: Focus & Flow page
trigger_condition: When the Daily Planner milestone (Phase 3 + 3.5) ships and slot events + retro + tasks-with-time-blocks data are flowing.
planted_date: 2026-05-21
status: dormant — concept locked, prerequisites pending
---

# Focus & Flow page (next-next milestone)

## Trigger

Open this seed when:

- Daily Planner milestone has shipped end-to-end
- `task_slots` / `slot_events` / end-of-slot check-in data is flowing
- Daily Retro auto-generates and is visible somewhere
- (Optionally) Phase 4 Guidelines are live so adherence is depth-aware

Without those, building this page is building on sand.

## What it is

A reflection-first AI-interpreted page that surfaces:

- Focus (focus-block time vs distraction)
- Overwhelm (P1 slippage + attention fragmentation + journal language)
- Plan adherence (P1+P2 scheduled-today completion %)

Modes for v1: **Mirror + Suggest**. Plan mode deferred.

## Authoritative concept doc

Full concept and decisions live in `.planning/notes/focus-page-concept.md`. Read that first when this seed activates. It captures:

- Why "Mental" was rejected as a frame
- Why "focus-blocks = scheduled tasks" (no new schema)
- Why slippage reasons come from journal extraction (not a UI input)
- Why mood is a lagging-indicator, not core
- Lean 4-phase v1 scope
- Architecture boundaries (wellbeing.summary() preserved, late-binding imports, structured AI outputs for future Bell wiring)

## Suggested first action when this seed activates

Run `/gsd:new-milestone` with the concept doc as the primary input. The questioning phase should be short — most decisions are already made. Most likely flow:

1. /gsd:new-milestone reads `notes/focus-page-concept.md`
2. Questioning verifies prerequisites are still true and concept hasn't drifted
3. Research focuses on: (a) any new patterns since concept was captured, (b) UI design for the page (sketch + Paper MCP)
4. Roadmap formalizes the 4 lean phases

## Related seeds

- `seeds/focus-suggest-bell-wiring.md` — Bell + Telegram nudges (v2 of Focus page)
- `seeds/mood-impact-tiles.md` — cross-domain mood-impact (v3 / "Rich" iteration)
