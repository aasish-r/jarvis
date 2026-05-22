---
title: Focus & Flow — Suggest mode wired to Bell + Telegram
trigger_condition: When Focus & Flow page v1 (Mirror + Suggest inline) ships and is in regular use.
planted_date: 2026-05-21
status: dormant
---

# Suggest → Bell → Telegram wiring (Focus page v2)

## Trigger

Activate when:
- Focus & Flow page v1 is shipped (Mirror + Suggest modes inline)
- User has actual data flowing and uses the page daily
- Suggest-mode outputs from v1 have proven they're not too noisy / not wrong

## Why this is a fast follow-up

In Focus page v1's concept doc (`notes/focus-page-concept.md`) the AI outputs are intentionally structured:

```python
{type: "suggestion", text: "Schedule a morning walk for tomorrow", action: "schedule_walk", priority: 2}
```

…not just narrative prose. That structure exists *specifically* so this seed is cheap to execute. The work breaks down to:

1. Materialize structured suggestions as Suggestion rows (already a domain — `domains/suggestions/`)
2. Bell already auto-mirrors to Telegram (per project.md key decisions)
3. Approve flow already exists; just need the right materializers per `action` type

So this could plausibly be 2-4 phases, not a full milestone.

## Plan mode (further future)

After Suggest+Bell+Telegram is solid, **Plan mode** becomes feasible — Jarvis actively reshapes the day's schedule with an approval gate. That's a third iteration; capture as a separate seed only if/when the user explicitly asks for it. Don't over-plan the future.

## Related

- Concept: `.planning/notes/focus-page-concept.md`
- Prerequisite seed: `.planning/seeds/focus-flow-page.md`
