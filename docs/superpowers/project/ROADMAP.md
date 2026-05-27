# Roadmap

## Milestones

- ✅ **v1.0 Calorie Editor** — Phases 1-4 (shipped 2026-05-20)
- ✅ **v1.5 Wellbeing Sensor** — built fast-mode against `docs/superpowers/` (shipped 2026-05-21)
- ✅ **v2.0a Daily Planner — Planning Layer** — Phases 5-11 (shipped 2026-05-27, Phase 12 deferred)

## Shipped phases

<details>
<summary>v1.0 Calorie Editor (Phases 1-4) — SHIPPED 2026-05-20</summary>

Specs and plans for v1.0 live in `../specs/` and `../plans/` with `2026-04-29` and `2026-05-02` date prefixes.

- [x] Phase 1: Ingredient Editor UI — completed 2026-05-19
- [x] Phase 2: Unit Conversions & Food Library — completed 2026-05-19
- [x] Phase 3: AI Extraction Integration — completed 2026-05-19
- [x] Phase 4: Portion Math — completed 2026-05-20

</details>

<details>
<summary>v1.5 Wellbeing Sensor — SHIPPED 2026-05-21</summary>

- Spec: [../specs/2026-05-20-digital-wellbeing-design.md](../specs/2026-05-20-digital-wellbeing-design.md)
- V1 plan: [../plans/2026-05-20-digital-wellbeing-progress.md](../plans/2026-05-20-digital-wellbeing-progress.md)
- V2/V3 plan: [../plans/2026-05-21-digital-wellbeing-v2-v3-build.md](../plans/2026-05-21-digital-wellbeing-v2-v3-build.md)

</details>

<details>
<summary>v2.0a Daily Planner — Planning Layer (Phases 5-11) — SHIPPED 2026-05-27</summary>

- [x] **Phase 5: Timezone Foundation** — `users.timezone`, canonical `today(user_id)` helper, audit wellbeing rollups (completed 2026-05-21) → [spec](../specs/2026-05-21-phase-05-timezone-foundation.md)
- [x] **Phase 6: Tasks UI (Board + List)** — Board + list views with priority, scheduling, inline edit (completed 2026-05-23) → [spec](../specs/2026-05-23-phase-06-tasks-ui.md)
- [x] **Phase 7: Guidelines Domain** — `guidelines/` domain (time budgets + rules) + management UI (completed 2026-05-22) → [spec](../specs/2026-05-22-phase-07-guidelines-domain.md)
- [x] **Phase 8: Google Calendar OAuth (Read-Only)** — OAuth connect, multi-calendar picker, refresh + reauth UX (completed 2026-05-22) → [spec](../specs/2026-05-22-phase-08-google-calendar-oauth-read-only.md)
- [x] **Phase 9: Planner Models + compute_day Boundary** — `time_blocks` table, `planner.compute_day()` boundary, manual slot CRUD (completed 2026-05-25) → [spec](../specs/2026-05-25-phase-09-planner-models-compute-day-boundary.md)
- [x] **Phase 10: Planner Page UI (Manual Mode)** — Day-view with time axis, drag-to-schedule, GCal overlay, Guidelines progress (completed 2026-05-26) → [spec](../specs/2026-05-26-phase-10-planner-page-ui-manual-mode.md)
- [x] **Phase 11: AI Day Planner + Validator + Proposal UI** — LLM call + deterministic validator + plan-as-diff approval UI (completed 2026-05-26) → [spec](../specs/2026-05-26-phase-11-ai-day-planner-validator-proposal-ui.md)

**Known gap:** Phase 12 (Telegram Day-Replan) deferred to next milestone.

</details>

## Carry-over

- [ ] **Phase 12: Telegram Day-Replan (Triage + Dispatcher)** — Triage layer + slot-action extractor + dispatcher → [spec](../specs/2026-05-27-phase-12-telegram-day-replan.md) *(no plan yet — run `superpowers:brainstorming` then `superpowers:writing-plans` to create one)*

## Progress

| Phase | Milestone | Plans Complete | Status | Completed |
|-------|-----------|---------------|--------|-----------|
| 1. Ingredient Editor UI | v1.0 | 2/2 | Complete | 2026-05-19 |
| 2. Unit Conversions & Food Library | v1.0 | 2/2 | Complete | 2026-05-19 |
| 3. AI Extraction Integration | v1.0 | 1/1 | Complete | 2026-05-19 |
| 4. Portion Math | v1.0 | 5/5 | Complete | 2026-05-20 |
| 5. Timezone Foundation | v2.0a | 3/3 | Complete | 2026-05-21 |
| 6. Tasks UI (Board + List) | v2.0a | 3/3 | Complete | 2026-05-23 |
| 7. Guidelines Domain | v2.0a | 3/3 | Complete | 2026-05-22 |
| 8. Google Calendar OAuth (Read-Only) | v2.0a | 3/3 | Complete | 2026-05-22 |
| 9. Planner Models + compute_day Boundary | v2.0a | 2/2 | Complete | 2026-05-25 |
| 10. Planner Page UI (Manual Mode) | v2.0a | 6/6 | Complete | 2026-05-26 |
| 11. AI Day Planner + Validator + Proposal UI | v2.0a | 5/5 | Complete | 2026-05-26 |
| 12. Telegram Day-Replan (Triage + Dispatcher) | (carry-over) | 0/? | Not started | — |

---
*Migrated from `.planning/ROADMAP.md` on 2026-05-27 — per-phase detail blocks now live in `../specs/2026-MM-DD-phase-NN-*.md` files.*
