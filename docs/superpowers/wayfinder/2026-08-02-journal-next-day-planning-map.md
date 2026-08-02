# Journal next-day planning — Wayfinder map

## Destination

An implementation-ready, review-first flow that turns an evening Journal entry into an editable tomorrow plan without silently changing tasks or accepted calendar blocks.

## Notes

Use `feature-delivery`; Journal is the input and review handoff, while Calendar owns planning. Preserve user-local scheduling, `user_id` scoping, and explicit confirmation for AI-derived changes.

## Decisions so far

- [Evening trigger and scope](2026-08-02-journal-next-day-planning/tickets/00-evening-trigger-and-scope.md) — automatically extract at 23:00 local and create one generic planning reminder even when no Journal entry exists.
- [Planning-only review](2026-08-02-journal-next-day-planning/tickets/01-planning-review.md) — review only planning changes in an editable, resumable modal before Calendar.
- [Calendar planning conversation](2026-08-02-journal-next-day-planning/tickets/02-calendar-tradeoffs.md) — generate immediately after review; ask one question only for a material tradeoff, then show the editable proposal.
- [Late Journal changes](2026-08-02-journal-next-day-planning/tickets/03-late-insight-updates.md) — retain **Extract insights** after 23:00 and reopen one reminder only for new or changed planning insights.

## Not yet specified

- None for the approved V1.

## Out of scope

- A global chat assistant or a persistent conversational rail outside Calendar.
- Automatic edits to an accepted block, automatic task updates, or artificial due dates from a bare “tomorrow.”
