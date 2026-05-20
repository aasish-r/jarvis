# Transparent Calorie Computation Editor

## What This Is

A feature for Jarvis's nutrition tracking that provides full ingredient-level calorie computation transparency. Users see how each meal's calories were calculated (qty × unit → grams × kcal/100g), can fix any step in the chain, save corrections to their personal food library, and handle batch/shared meals with portion math (prepared vs consumed quantities).

## Core Value

When a calorie calculation is wrong, the user can see exactly *why* it's wrong and fix the specific thing that's off — not just override the final number.

## Current State

**Shipped:** v1.0 (2026-05-20)

The full ingredient editor, food library persistence, AI extraction integration, and portion math are live in production. The system handles:
- Editing confirmed meals at the ingredient level (qty, unit, grams, kcal, macros)
- Saving corrections to a personal food library (kcal/100g + unit→gram conversions)
- AI extraction consulting saved conversions before LLM fallback
- Portion math for batch meals ("made 500g, had 250g" → correct kcal scaling)
- Fail-loud behavior when portion data is invalid (surfaces error rather than silent wrong answer)

**Codebase:** ~30,800 LOC (Python + TypeScript)
**Stack:** FastAPI, React 19, SQLAlchemy async, SQLite, LiteLLM, Tailwind 4

## Requirements

### Validated

- ✓ EDIT-01..08: Full ingredient editor with editable fields, add/remove, autocomplete — v1.0
- ✓ FOOD-01..04: Food library persistence with unit conversions and extrapolation — v1.0
- ✓ AIEX-01..02: AI extraction using saved conversions with confidence tagging — v1.0
- ✓ SPEC-1..7: Portion math with prepared/consumed scaling end-to-end — v1.0

### Active

(None — next milestone requirements TBD via `/gsd:new-milestone`)

### Out of Scope

- Text-box correction parsing — corrections via UI only; more reliable than NLP
- Formula decoration in UI — show editable fields, not "qty × kcal/100g = X"
- Shared food library across users — user-scoped data model
- Bulk food library management page — user edits per-ingredient in context (v2 candidate)
- Confidence indicator per ingredient — v2 candidate
- History of corrections — v2 candidate

## Constraints

- **Tech stack**: SQLAlchemy models, FastAPI services, React/Tailwind frontend
- **Data model**: Unit conversions are per-user (scoped by user_id)
- **AI integration**: Extraction engine checks user's saved conversions before LLM fallback
- **Wire contract**: Storage holds SCALED values; PATCH bodies carry RECIPE-VIEW values; server scales on persist

## Key Decisions

| Decision | Rationale | Outcome |
|----------|-----------|---------|
| UI-only corrections (no text-box NLP) | More reliable, clear intent boundary | ✓ Good |
| Per-ingredient inline "save for future" | Extends existing correction flow naturally | ✓ Good |
| Unit conversions in dedicated table | Clean relational model; queryable during extraction | ✓ Good |
| SCALED storage + RECIPE-VIEW PATCH bodies | Clean separation of display vs persistence math | ✓ Good |
| Fail-loud (None kcal) on invalid portions | Surfaces error to user instead of silent wrong answer | ✓ Good |
| Progressive disclosure (✐ split portion) | Non-portion meals aren't cluttered with extra fields | ✓ Good |

## Seeds for Next Milestone

- Remember/re-log previous meals ("had yesterday's salad") — see `.planning/seeds/remember-meals.md`
- JetBrains Mono font token fix (cosmetic) — see `.planning/todos/pending/jetbrains-mono-token-fix.md`
- v2 UX candidates: confidence indicators, correction history, bulk food library management

---
*Last updated: 2026-05-20 after v1.0 milestone*
