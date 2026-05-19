# Transparent Calorie Computation Editor

## What This Is

A feature for Jarvis's nutrition tracking that replaces the flat calorie edit form with a full ingredient-level computation editor. Users can see how each meal's calories were calculated (qty × unit → grams × kcal/100g), fix any step in the chain, and optionally save corrections (both calorie density and unit-to-gram conversions) to their personal food library for future use.

## Core Value

When a calorie calculation is wrong, the user can see exactly *why* it's wrong and fix the specific thing that's off — not just override the final number.

## Requirements

### Validated

- ✓ Ingredient-level data stored per meal (MealIngredient model) — existing
- ✓ Food item library with kcal_per_100g (FoodItem model) — existing
- ✓ User food corrections API (upsert_user_correction) — existing
- ✓ IngredientEditor component with inline editing — existing
- ✓ IngredientDetailsPanel with macro editing + "save as my food" — existing
- ✓ Food search autocomplete — existing

### Active

- [ ] Replace flat MealEditForm with ingredient-expanded editor for confirmed meals
- [ ] Show editable fields: name, qty, unit, grams_equivalent, kcal per ingredient
- [ ] Show editable macro fields: protein_g, carbs_g, fat_g, fiber_g per ingredient
- [ ] "Save for future" checkbox saves kcal/100g to user's food library
- [ ] "Save for future" also saves unit→gram conversions (e.g., 1 spray = 0.5g)
- [ ] Unit conversions table for user-defined qty/unit → grams mappings
- [ ] AI extraction uses saved unit conversions before LLM guesses
- [ ] Total kcal auto-recomputes from ingredient sum when ingredients are edited

### Out of Scope

- Text-box parsing of correction statements — corrections via UI only
- Formula decoration in the UI — show editable fields, not "qty × kcal/100g = X"
- Bulk food library management — user edits per-ingredient in context

## Context

- The existing `MealEditForm` in `DayMealsList.tsx` shows only flat fields (name, total_kcal, time, cheat)
- `IngredientEditor` already exists but is only used in the pending-meal approval flow, not for confirmed meal edits
- The LLM extraction sometimes produces wildly wrong gram estimates (e.g., "10 oil sprays" → 1000g)
- The `foods` domain has `upsert_user_correction` for kcal/100g but no unit conversion storage
- Gram conversions are currently LLM-guessed with no user feedback loop

## Constraints

- **Tech stack**: Must use existing SQLAlchemy models, FastAPI services, React/Tailwind frontend
- **Data model**: Unit conversions must be per-user (scoped by user_id like all other data)
- **AI integration**: Extraction engine must check user's saved conversions before LLM fallback

## Key Decisions

| Decision | Rationale | Outcome |
|----------|-----------|---------|
| UI-only corrections (no text-box parsing) | More reliable than NLP; clear intent boundary | — Pending |
| Per-ingredient inline checkbox for "save for future" | Already works for kcal; extend to gram conversions | — Pending |
| Unit conversions stored in dedicated table | Clean relational model; queryable during extraction | — Pending |

## Evolution

This document evolves at phase transitions and milestone boundaries.

**After each phase transition** (via `/gsd-transition`):
1. Requirements invalidated? → Move to Out of Scope with reason
2. Requirements validated? → Move to Validated with phase reference
3. New requirements emerged? → Add to Active
4. Decisions to log? → Add to Key Decisions
5. "What This Is" still accurate? → Update if drifted

**After each milestone** (via `/gsd:complete-milestone`):
1. Full review of all sections
2. Core Value check — still the right priority?
3. Audit Out of Scope — reasons still valid?
4. Update Context with current state

---
*Last updated: 2026-05-19 after initialization*
