# Milestones

## v1.0 — Transparent Calorie Computation Editor

**Shipped:** 2026-05-20
**Phases:** 4 | **Plans:** 10

### Delivered

Full ingredient-level calorie computation editor with portion math. Users can see how each meal's calories were calculated, fix any step in the chain, save corrections to their personal food library, and handle shared/batch meals with prepared/consumed portion tracking.

### Key Accomplishments

1. Replaced flat MealEditForm with ingredient-expanded editor (qty, unit, grams, kcal, macros per ingredient)
2. Built unit_conversions table + "Save for future" flow that persists both kcal/100g and unit→gram mappings
3. Wired AI extraction to consult user's food library before LLM guessing (with confidence upgrade)
4. Implemented portion math pipeline: prepared_total_g / consumed_g scaling with fail-loud on invalid denominators
5. Editor exposes portion fields behind progressive `✐ split portion` affordance

### Stats

- Timeline: 2 days (2026-05-19 → 2026-05-20)
- Commits: ~52 in milestone scope
- Codebase: ~30,800 LOC (Python + TypeScript)

### Known Deferred Items

- JetBrains Mono font token mismatch (cosmetic, pre-existing) — see `.planning/todos/pending/jetbrains-mono-token-fix.md`

### Archives

- [v1.0-ROADMAP.md](milestones/v1.0-ROADMAP.md)
- [v1.0-REQUIREMENTS.md](milestones/v1.0-REQUIREMENTS.md)
