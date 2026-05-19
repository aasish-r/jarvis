# Requirements: Transparent Calorie Computation Editor

**Defined:** 2026-05-19
**Core Value:** When a calorie calculation is wrong, the user can see exactly why and fix the specific thing that's off.

## v1 Requirements

### Ingredient Editor

- [ ] **EDIT-01**: User can see ingredient breakdown with per-item kcal when editing a confirmed meal
- [ ] **EDIT-02**: User can edit qty, unit, and grams_equivalent for each ingredient
- [ ] **EDIT-03**: User can edit kcal for each ingredient
- [ ] **EDIT-04**: User can edit macros (protein_g, carbs_g, fat_g, fiber_g) for each ingredient
- [ ] **EDIT-05**: Total meal kcal auto-recomputes as sum of ingredient kcals when ingredients are edited
- [ ] **EDIT-06**: User can add new ingredients to a confirmed meal
- [ ] **EDIT-07**: User can remove ingredients from a confirmed meal
- [ ] **EDIT-08**: Food name autocomplete works when editing ingredient names in confirmed meals

### Food Library Persistence

- [ ] **FOOD-01**: User can check "Save for future" to persist kcal/100g and macros to their food library
- [ ] **FOOD-02**: User can check "Save for future" to persist unit→gram conversions (e.g., 1 spray = 0.5g)
- [ ] **FOOD-03**: Unit conversions are stored per-user in a dedicated table
- [ ] **FOOD-04**: When saving unit conversions, system extrapolates from edited values (e.g., user says "10 sprays = 5g" → stores 1 spray = 0.5g)

### AI Extraction Integration

- [ ] **AIEX-01**: Extraction engine checks user's saved unit conversions before falling back to LLM guess
- [ ] **AIEX-02**: Extraction engine uses user's food library kcal/100g values when available

## v2 Requirements

### Enhanced UX

- **UXV2-01**: Confidence indicator per ingredient showing data source quality
- **UXV2-02**: History of corrections showing how values changed over time
- **UXV2-03**: Bulk food library management page

## Out of Scope

| Feature | Reason |
|---------|--------|
| Text-box correction parsing | Corrections via UI only — more reliable than NLP intent detection |
| Formula visualization in editor | Show editable fields, not mathematical expressions |
| Shared food library across users | User-scoped data model; no multi-tenant sharing |

## Traceability

| Requirement | Phase | Status |
|-------------|-------|--------|
| EDIT-01 | Phase 1 | Pending |
| EDIT-02 | Phase 1 | Pending |
| EDIT-03 | Phase 1 | Pending |
| EDIT-04 | Phase 1 | Pending |
| EDIT-05 | Phase 1 | Pending |
| EDIT-06 | Phase 1 | Pending |
| EDIT-07 | Phase 1 | Pending |
| EDIT-08 | Phase 1 | Pending |
| FOOD-01 | Phase 2 | Pending |
| FOOD-02 | Phase 2 | Pending |
| FOOD-03 | Phase 2 | Pending |
| FOOD-04 | Phase 2 | Pending |
| AIEX-01 | Phase 3 | Pending |
| AIEX-02 | Phase 3 | Pending |

**Coverage:**
- v1 requirements: 14 total
- Mapped to phases: 14
- Unmapped: 0 ✓

---
*Requirements defined: 2026-05-19*
*Last updated: 2026-05-19 after initial definition*
