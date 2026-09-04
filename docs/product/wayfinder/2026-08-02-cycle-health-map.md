# Cycle health context — Wayfinder map

## Destination

An implementation-ready design for low-friction period logging that derives clearly labelled cycle-phase estimates from logged cycle starts and makes the timing of separate physical and mental health records easy to review.

## Notes

Domain: personal health tracking. Keep Physical and Mental histories separate; Whole Health is a factual, read-only cross-domain view. Phase context is an estimate, never a diagnosis, causal claim, fertility prediction, contraception aid, or pregnancy guidance. Consult `feature-delivery` before any implementation.

## Decisions so far

- [Scope and surface boundary](2026-08-02-cycle-health/tickets/00-scope-and-surface-boundary.md) — use logged starts to improve estimates over time; log in Physical Health and review cross-domain context in Whole Health.
- [Cycle estimate contract](2026-08-02-cycle-health/tickets/01-cycle-estimate-contract.md) — explicit start/end dates, no estimate until two starts, and neutral estimated phase keys.
- [Calendar check-in interaction](2026-08-02-cycle-health/tickets/02-calendar-check-in-interaction.md) — compact selected-day panel with optional, separately stored physical and mental check-ins.
- [Comparative cycle-tracker research](2026-08-02-cycle-health/tickets/05-comparative-cycle-tracker-research.md) — retain the compact calendar panel, but distinguish confirmed data from estimates and add factual source-linked review.
- [Whole Health cycle context](2026-08-02-cycle-health/tickets/03-whole-health-cycle-context.md) — state direct, date-relative timing in a compact range summary and source-linked timeline metadata.
- [History and visit-brief context](2026-08-02-cycle-health/tickets/04-history-and-visit-brief-context.md) — preserve separate histories; include removable, default-on cycle timing in relevant visit briefs.

## Open tickets

| Ticket | Type | Status | Blocked by |
| --- | --- | --- | --- |
No open tickets remain. The destination is ready for the feature-delivery specification and implementation plan.

## Not yet specified

- What factual longer-term pattern summaries are useful once enough cycle and issue data exists.
- Whether reminders would be valuable after the core capture and review flow proves useful.

## Out of scope

- Ovulation, fertile-window, contraception, pregnancy, or medical-risk predictions; this effort is for personal health management only.
- Collapsing Physical and Mental issue capture or histories into a period-specific record type.
