---
phase: 03-ai-extraction-integration
reviewed: 2026-05-19T12:00:00Z
depth: standard
files_reviewed: 5
files_reviewed_list:
  - backend/app/ai/unit_conversion.py
  - backend/app/ai/enrich.py
  - backend/tests/ai/test_unit_conversion.py
  - backend/tests/ai/test_enrich.py
  - backend/tests/ai/test_food_lookup.py
findings:
  critical: 2
  warning: 4
  info: 0
  total: 6
status: issues_found
---

# Phase 3: Code Review Report

**Reviewed:** 2026-05-19T12:00:00Z
**Depth:** standard
**Files Reviewed:** 5
**Status:** issues_found

## Summary

Reviewed the AI extraction integration layer: unit conversion logic, meal enrichment pipeline, and their test suites. The core computation logic (macro scaling, unit conversion priority chain) is well-structured. However, two critical issues exist around missing input validation that could cause runtime crashes in production when the LLM produces malformed extraction output. Additionally, a potential SQLite compatibility issue with JSON array queries could silently prevent alias-based food lookups from ever matching.

## Critical Issues

### CR-01: Missing KeyError protection for malformed ingredient dicts in enrich_meal_extractions

**File:** `backend/app/ai/enrich.py:61`
**Issue:** The enrichment loop accesses `ing["name"]`, `ing["qty"]`, and `ing["unit"]` (lines 61, 87-88) from unvalidated dicts. The `parsed_data` field is a raw `dict` (not a validated Pydantic model at this point), and its `ingredients` entries come directly from LLM extraction output. If the LLM omits any required key (which happens in practice with unpredictable LLM output), the entire enrichment call crashes with a `KeyError`, potentially losing all other successfully-extracted items in the same batch.

**Fix:** Validate each ingredient dict before processing, either by parsing through `IngredientExtraction` Pydantic model or by using `.get()` with defaults and skipping malformed entries:
```python
for ing in ingredients:
    # Validate required keys; skip malformed ingredients
    name = ing.get("name")
    qty = ing.get("qty")
    unit = ing.get("unit")
    if not name or qty is None or not unit:
        issues.append(f"Skipping malformed ingredient: {ing.get('raw_text', 'unknown')}")
        continue
    result = await lookup.resolve(name)
    # ... rest of processing with validated name, qty, unit
```

### CR-02: Division by zero in upsert_unit_conversion

**File:** `backend/app/domains/foods/service.py:80`
**Issue:** `grams_per_unit = grams_total / qty` performs division without checking if `qty` is zero. This function is called from the router when a user saves a unit conversion correction. A qty of 0 (e.g., from a frontend bug or malformed request) would produce an unhandled `ZeroDivisionError`, returning a 500 to the user.

**Fix:** Guard against zero qty at the top of the function:
```python
async def upsert_unit_conversion(
    db: AsyncSession,
    user_id: str,
    food_name: str,
    unit: str,
    qty: float,
    grams_total: float,
) -> UnitConversion:
    if qty <= 0:
        raise ValueError("qty must be positive")
    norm = normalize(food_name)
    grams_per_unit = grams_total / qty
```

Or better, validate at the schema/router level with a Pydantic `gt=0` constraint on the `qty` field.

## Warnings

### WR-01: FoodItem.aliases.contains() unreliable on SQLite JSON columns

**File:** `backend/app/ai/food_lookup.py:95`
**Issue:** The query uses `FoodItem.aliases.contains([norm])` to check if a normalized name exists in the JSON array column `aliases`. SQLAlchemy's `.contains()` on a `JSON` column in SQLite uses `json_each()` internally (SQLAlchemy 2.0+), but this behavior varies by SQLAlchemy version and SQLite build. If it falls back to string matching (LIKE '%...%'), it may produce false positives or silently never match. The entire alias lookup path is also untested (all tests use `aliases=[]`).

**Fix:** Use an explicit JSON function or test alias matching explicitly:
```python
from sqlalchemy import func

# Explicit SQLite JSON containment check
.where(or_(
    FoodItem.name_normalized == norm,
    func.json_each(FoodItem.aliases).table_valued("value").c.value == norm,
))
```

Or at minimum, add a test that exercises alias-based matching to verify the ORM generates valid SQL for the production SQLite engine.

### WR-02: Duplicate normalize function creates drift risk

**File:** `backend/app/ai/food_lookup.py:23-26`
**Issue:** An identical `normalize()` function is defined in both `app.ai.food_lookup` (line 23) and `app.domains.foods.service` (line 13). The `unit_conversion.py` imports from `app.domains.foods.service`, but `food_lookup.py` uses its own local copy. If one is updated without the other, food name normalization will diverge between the lookup and conversion paths, causing silent lookup misses (e.g., a user saves a correction via `service.normalize` but the lookup in `food_lookup.normalize` no longer matches).

**Fix:** Remove the local `normalize` from `food_lookup.py` and import from the canonical location:
```python
from app.domains.foods.service import normalize
```

### WR-03: USDA 4xx errors (non-429) lack audit logging

**File:** `backend/app/ai/food_lookup.py:110-120`
**Issue:** When USDA returns 5xx or 429, the code logs to the audit table with the status code and returns None gracefully. However, for other 4xx errors (400 bad request, 401/403 unauthorized due to expired API key), `raise_for_status()` throws an exception. While caught by the outer `try/except` in `resolve()`, the error is only logged at WARNING level with no audit trail. An expired USDA API key (403) would silently degrade all food lookups to LLM-only without any persistent record for debugging.

**Fix:** Move `raise_for_status()` into a broader status check that also audits 4xx:
```python
if r.status_code >= 400:
    await log_llm_call(
        self.db, self.user_id, "food_lookup_usda",
        name, {"status": r.status_code, "body": r.text[:200]}, "usda",
    )
    if r.status_code >= 500 or r.status_code == 429:
        return None
    return None  # 4xx: also gracefully degrade
```

### WR-04: enrich.py user-declared kcal path always appends issue string

**File:** `backend/app/ai/enrich.py:84`
**Issue:** On line 84, every user-declared kcal ingredient unconditionally appends to the `issues` list: `issues.append(f"{ing['name']}: using user-declared {kcal:.0f} kcal")`. This is not an error or warning -- it is informational logging that a user declaration was used. However, `resolution_issues` (line 149) is intended to surface problems to the user for correction. Including successful user declarations as "issues" pollutes the signal, making it harder for the user to identify actual problems that need attention.

**Fix:** Only append to `issues` when there is an actual problem (e.g., the food did not resolve). The informational aspect can be tracked via `kcal_source: "user_declared"` which is already in the enriched ingredient:
```python
if user_kcal is not None:
    kcal = float(user_kcal)
    if food and food.kcal_per_100g and food.kcal_per_100g > 0:
        # ... compute macros
    else:
        # ... zero macros
    kcal_source = "user_declared"
    if result.issue:
        issues.append(result.issue)
    # Remove the unconditional issues.append -- kcal_source field already signals this
```

---

_Reviewed: 2026-05-19T12:00:00Z_
_Reviewer: Claude (gsd-code-reviewer)_
_Depth: standard_
