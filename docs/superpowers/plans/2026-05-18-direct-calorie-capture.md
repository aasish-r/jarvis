# Direct-Calorie Capture Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Allow users to capture calories directly ("Had 300 cal chips", "Burnt 250 cal in yoga") with the user-declared kcal as authoritative across all capture surfaces (Telegram, Fitness page, Today journal).

**Architecture:** Extend `IngredientExtraction` schema with `kcal_user_declared`; add `calories_burned_user_declared` to workout `parsed_data`. Update extraction prompt to recognize "N cal/kcal/calories" tokens. In `enrich_meal_extractions`, when `kcal_user_declared` is set, use it as authoritative kcal and back-scale macros from USDA per-100g if a food match exists. In `_materialize_fitness` and `preview_calories_from_parsed`, short-circuit to user-declared kcal and set `calorie_source="user_declared"`. No DB migration; reuses existing nullable columns.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy (async), Pydantic v2, pytest-asyncio, LiteLLM.

**Spec:** `docs/superpowers/specs/2026-05-18-direct-calorie-capture-design.md`

---

## File map

**Modify:**
- `backend/app/ai/schemas.py` — add `kcal_user_declared` to `IngredientExtraction`.
- `backend/app/ai/prompts.py` — extend `extraction_prompt` ingredient/workout schemas; mirror in `reparse_prompt`.
- `backend/app/ai/enrich.py` — branch on `kcal_user_declared` in `enrich_meal_extractions`; emit `kcal_source`.
- `backend/app/domains/suggestions/service.py` — branch on `calories_burned_user_declared` in `_materialize_fitness`.
- `backend/app/domains/fitness/calories.py` — short-circuit `preview_calories_from_parsed` on user-declared kcal.

**Test files (modify or create):**
- `backend/tests/ai/test_enrich.py` — three new tests for user-declared kcal paths.
- `backend/tests/domains/test_suggestions.py` — new tests for materializer branching.
- `backend/tests/domains/test_fitness_calories.py` — new test for preview short-circuit (verify file exists; create if not).
- `backend/tests/ai/test_meal_extractor.py` — extend GOLDEN with user-declared cases.

---

## Task 1: Schema — add `kcal_user_declared` to `IngredientExtraction`

**Files:**
- Modify: `backend/app/ai/schemas.py:23-28`
- Test: `backend/tests/ai/test_extraction_schemas.py`

- [ ] **Step 1: Write the failing test**

Append to `backend/tests/ai/test_extraction_schemas.py`:

```python
def test_ingredient_extraction_supports_user_declared_kcal():
    from app.ai.schemas import IngredientExtraction

    ing = IngredientExtraction(
        raw_text="300 cal chips",
        name="chips",
        qty=1,
        unit="serving",
        kcal_user_declared=300,
    )
    assert ing.kcal_user_declared == 300


def test_ingredient_extraction_kcal_user_declared_optional():
    from app.ai.schemas import IngredientExtraction

    ing = IngredientExtraction(raw_text="200g paneer", name="paneer", qty=200, unit="g")
    assert ing.kcal_user_declared is None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && pytest tests/ai/test_extraction_schemas.py::test_ingredient_extraction_supports_user_declared_kcal -v`
Expected: FAIL with `ValidationError` or `AttributeError` — `kcal_user_declared` is not a field on `IngredientExtraction`.

- [ ] **Step 3: Add the field**

Edit `backend/app/ai/schemas.py`, locate the `IngredientExtraction` class (currently lines ~23-28) and add the field:

```python
class IngredientExtraction(BaseModel):
    raw_text: str  # "200g low fat paneer"
    name: str  # "paneer"
    qty: float
    unit: str  # g | ml | piece | tbsp | tsp | cup | bowl | slice
    food_hint: str | None = None  # "rice_cooked", "oil", "onion"
    kcal_user_declared: float | None = None  # explicit kcal stated by user ("300 cal chips")
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && pytest tests/ai/test_extraction_schemas.py -v`
Expected: PASS for both new tests; all existing tests in this file still pass.

- [ ] **Step 5: Commit**

```bash
git add backend/app/ai/schemas.py backend/tests/ai/test_extraction_schemas.py
git commit -m "feat(ai): add kcal_user_declared to IngredientExtraction schema"
```

---

## Task 2: Enrichment — kcal authority + macro back-scaling (with food match)

**Files:**
- Modify: `backend/app/ai/enrich.py`
- Test: `backend/tests/ai/test_enrich.py`

- [ ] **Step 1: Write the failing test**

Append to `backend/tests/ai/test_enrich.py`:

```python
async def test_enrich_user_declared_kcal_with_food_match_back_scales_macros(db, sample_user):
    """When user declares kcal and food resolves, macros scale from per-100g ratio."""
    food = FoodItem(
        name="chips",
        name_normalized="chips",
        aliases=[],
        kcal_per_100g=540,
        protein_g_per_100g=7,
        carbs_g_per_100g=50,
        fat_g_per_100g=35,
        fiber_g_per_100g=4,
        source="seed",
        confidence="high",
    )
    db.add(food)
    await db.flush()

    item = ExtractedItem(
        type="meal",
        body_text="Had 300 cal chips",
        parsed_data={
            "meal_type": "snack",
            "meal_name": "chips",
            "ingredients": [
                {
                    "raw_text": "300 cal chips",
                    "name": "chips",
                    "qty": 1,
                    "unit": "serving",
                    "kcal_user_declared": 300,
                }
            ],
            "is_cheat_meal": False,
        },
    )

    enriched = await enrich_meal_extractions(db, sample_user.id, [item], llm=None, usda_api_key="")
    pd = enriched[0].parsed_data
    ing = pd["ingredients"][0]

    # User-declared kcal is authoritative
    assert ing["kcal"] == pytest.approx(300, abs=0.5)
    # Macros scaled from per-100g: ratio = 300/540 ≈ 0.5556
    # protein: 7 * 0.5556 ≈ 3.9; carbs: 50 * 0.5556 ≈ 27.8; fat: 35 * 0.5556 ≈ 19.4
    assert ing["protein_g"] == pytest.approx(3.9, abs=0.2)
    assert ing["carbs_g"] == pytest.approx(27.8, abs=0.5)
    assert ing["fat_g"] == pytest.approx(19.4, abs=0.5)
    assert ing["kcal_source"] == "user_declared"
    assert pd["total_kcal"] == pytest.approx(300, abs=0.5)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && pytest tests/ai/test_enrich.py::test_enrich_user_declared_kcal_with_food_match_back_scales_macros -v`
Expected: FAIL — current enrichment ignores `kcal_user_declared` and computes kcal from grams (qty=1 unit="serving" → grams=0 → kcal=0).

- [ ] **Step 3: Implement the user-declared branch in enrichment**

Edit `backend/app/ai/enrich.py`. Locate the per-ingredient loop in `enrich_meal_extractions` (currently around lines 50-95). Replace the body of the `for ing in ingredients:` loop with:

```python
        for ing in ingredients:
            result = await lookup.resolve(ing["name"])
            food = result.food_item
            user_kcal = ing.get("kcal_user_declared")

            if user_kcal is not None:
                kcal = float(user_kcal)
                if food and food.kcal_per_100g and food.kcal_per_100g > 0:
                    ratio = kcal / food.kcal_per_100g
                    protein = (food.protein_g_per_100g or 0) * ratio
                    carbs = (food.carbs_g_per_100g or 0) * ratio
                    fat = (food.fat_g_per_100g or 0) * ratio
                    fiber = food.fiber_g_per_100g
                    fiber_value = fiber * ratio if fiber else None
                    grams = round(ratio * 100, 1)
                else:
                    protein = 0
                    carbs = 0
                    fat = 0
                    fiber_value = None
                    grams = 0
                kcal_source = "user_declared"
                if result.issue:
                    issues.append(result.issue)
                issues.append(f"{ing['name']}: using user-declared {kcal:.0f} kcal")
            else:
                grams = to_grams(
                    ing["qty"],
                    ing["unit"],
                    ing.get("food_hint"),
                    fallback_serving_g=food.serving_weight_g if food else None,
                )
                if grams is None:
                    grams = 0
                    issues.append(f"{ing['name']}: unit '{ing['unit']}' unresolvable")
                factor = grams / 100 if grams else 0
                kcal = (food.kcal_per_100g if food else 0) * factor
                protein = (
                    (food.protein_g_per_100g if food else 0) * factor
                    if food and food.protein_g_per_100g
                    else 0
                )
                carbs = (
                    (food.carbs_g_per_100g if food else 0) * factor
                    if food and food.carbs_g_per_100g
                    else 0
                )
                fat = (
                    (food.fat_g_per_100g if food else 0) * factor
                    if food and food.fat_g_per_100g
                    else 0
                )
                fiber = food.fiber_g_per_100g if food else None
                fiber_value = fiber * factor if fiber else None
                kcal_source = "computed"
                if result.issue:
                    issues.append(result.issue)

            enriched.append(
                {
                    **ing,
                    "grams_equivalent": grams,
                    "kcal": round(kcal, 1),
                    "protein_g": round(protein, 1),
                    "carbs_g": round(carbs, 1),
                    "fat_g": round(fat, 1),
                    "fiber_g": round(fiber_value, 1) if fiber_value is not None else None,
                    "confidence": result.confidence,
                    "source": result.source,
                    "food_item_id": food.id if food else None,
                    "kcal_source": kcal_source,
                }
            )
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && pytest tests/ai/test_enrich.py::test_enrich_user_declared_kcal_with_food_match_back_scales_macros -v`
Expected: PASS.

- [ ] **Step 5: Run full enrich test file to confirm no regressions**

Run: `cd backend && pytest tests/ai/test_enrich.py -v`
Expected: All tests PASS, including pre-existing ones (`test_enrich_fills_macros_and_totals`, `test_enrich_flags_unresolved`).

- [ ] **Step 6: Commit**

```bash
git add backend/app/ai/enrich.py backend/tests/ai/test_enrich.py
git commit -m "feat(ai): use user-declared kcal as authoritative in enrichment"
```

---

## Task 3: Enrichment — user-declared kcal with no food match

**Files:**
- Test: `backend/tests/ai/test_enrich.py`

- [ ] **Step 1: Write the test**

Append to `backend/tests/ai/test_enrich.py`:

```python
async def test_enrich_user_declared_kcal_with_no_food_match_uses_kcal_only(db, sample_user):
    """When user declares kcal and food does NOT resolve, kcal stands alone, macros are 0."""
    item = ExtractedItem(
        type="meal",
        body_text="Had 300 cal mystery_food",
        parsed_data={
            "meal_type": "snack",
            "meal_name": "mystery",
            "ingredients": [
                {
                    "raw_text": "300 cal mystery_food",
                    "name": "mystery_food_xyz",
                    "qty": 1,
                    "unit": "serving",
                    "kcal_user_declared": 300,
                }
            ],
            "is_cheat_meal": False,
        },
    )
    enriched = await enrich_meal_extractions(db, sample_user.id, [item], llm=None, usda_api_key="")
    pd = enriched[0].parsed_data
    ing = pd["ingredients"][0]

    assert ing["kcal"] == pytest.approx(300, abs=0.5)
    assert ing["protein_g"] == 0
    assert ing["carbs_g"] == 0
    assert ing["fat_g"] == 0
    assert ing["fiber_g"] is None
    assert ing["kcal_source"] == "user_declared"
    # total_kcal must include user-declared even when source is unresolved
    assert pd["total_kcal"] == pytest.approx(300, abs=0.5)
```

- [ ] **Step 2: Run test to verify it passes**

Run: `cd backend && pytest tests/ai/test_enrich.py::test_enrich_user_declared_kcal_with_no_food_match_uses_kcal_only -v`
Expected: FAIL initially because the `countable` filter at the bottom of the loop currently excludes rows where `source=="unresolved" and kcal==0`. Our user-declared row has `kcal=300` (non-zero) so it should be included. Verify the test result — if it FAILS due to `total_kcal` being None, see Step 3.

- [ ] **Step 3: Verify the countable filter handles user-declared correctly**

Open `backend/app/ai/enrich.py` and locate this line (currently after the loop):

```python
        countable = [e for e in enriched if not (e["source"] == "unresolved" and e["kcal"] == 0)]
```

For an unresolved food with user-declared kcal, `source="unresolved"` and `kcal=300`. The filter `not (unresolved and 0)` → `not False` → `True` (kept). So the test should PASS without filter changes.

If Step 2 FAILED, debug why. If Step 2 PASSED, proceed.

Run: `cd backend && pytest tests/ai/test_enrich.py::test_enrich_user_declared_kcal_with_no_food_match_uses_kcal_only -v`
Expected: PASS.

- [ ] **Step 4: Commit**

```bash
git add backend/tests/ai/test_enrich.py
git commit -m "test(ai): user-declared kcal with no food match"
```

---

## Task 4: Enrichment — compound user-declared kcal sums correctly

**Files:**
- Test: `backend/tests/ai/test_enrich.py`

- [ ] **Step 1: Write the test**

Append to `backend/tests/ai/test_enrich.py`:

```python
async def test_enrich_compound_user_declared_kcal_sums_total(db, sample_user):
    """'Had 300 cal chips and 200 cal soda' → total_kcal=500."""
    item = ExtractedItem(
        type="meal",
        body_text="Had 300 cal chips and 200 cal soda",
        parsed_data={
            "meal_type": "snack",
            "meal_name": "chips and soda",
            "ingredients": [
                {
                    "raw_text": "300 cal chips",
                    "name": "chips_xyz",
                    "qty": 1,
                    "unit": "serving",
                    "kcal_user_declared": 300,
                },
                {
                    "raw_text": "200 cal soda",
                    "name": "soda_xyz",
                    "qty": 1,
                    "unit": "serving",
                    "kcal_user_declared": 200,
                },
            ],
            "is_cheat_meal": False,
        },
    )
    enriched = await enrich_meal_extractions(db, sample_user.id, [item], llm=None, usda_api_key="")
    pd = enriched[0].parsed_data

    assert pd["total_kcal"] == pytest.approx(500, abs=0.5)
    assert len(pd["ingredients"]) == 2
    assert all(i["kcal_source"] == "user_declared" for i in pd["ingredients"])
```

- [ ] **Step 2: Run test to verify it passes**

Run: `cd backend && pytest tests/ai/test_enrich.py::test_enrich_compound_user_declared_kcal_sums_total -v`
Expected: PASS.

- [ ] **Step 3: Run full enrich suite to confirm no regressions**

Run: `cd backend && pytest tests/ai/test_enrich.py -v`
Expected: All tests PASS.

- [ ] **Step 4: Commit**

```bash
git add backend/tests/ai/test_enrich.py
git commit -m "test(ai): compound user-declared kcal sums into total"
```

---

## Task 5: Workout materializer — user-declared kcal short-circuits MET

**Files:**
- Modify: `backend/app/domains/suggestions/service.py:196-221` (`_materialize_fitness`)
- Test: `backend/tests/domains/test_suggestions.py`

- [ ] **Step 1: Write the failing test**

Append to `backend/tests/domains/test_suggestions.py`:

```python
async def test_approve_workout_with_user_declared_kcal_skips_met(client, fitness_auth_headers, db):
    """Burnt 250 cal in yoga → log has kcal=250, met=None, source='user_declared'."""
    me = (await client.get("/api/profile", headers=fitness_auth_headers)).json()["user_id"]
    sug = Suggestion(
        user_id=me,
        type="workout",
        body_text="Burnt 250 cal in yoga",
        parsed_data={
            "log_type": "workout",
            "exercise_name": "yoga",
            "calories_burned_user_declared": 250,
        },
        status="pending",
    )
    db.add(sug)
    await db.flush()

    r = await client.post(f"/api/suggestions/{sug.id}/approve", headers=fitness_auth_headers)
    assert r.status_code == 200, r.text
    assert r.json()["created_record"]["table"] == "fitness"

    from sqlalchemy import select

    from app.domains.fitness.models import PhysicalFitnessLog

    rows = (
        await db.execute(select(PhysicalFitnessLog).where(PhysicalFitnessLog.user_id == me))
    ).scalars().all()
    assert len(rows) == 1
    log = rows[0]
    assert log.calories_burned == 250
    assert log.met_value is None
    assert log.calorie_source == "user_declared"
    assert log.exercise_name == "yoga"
    assert log.duration_minutes is None


async def test_approve_workout_falls_back_to_met_when_no_user_kcal(
    client, fitness_auth_headers, db
):
    """Regression guard: existing MET path still works when no user-declared kcal."""
    me = (await client.get("/api/profile", headers=fitness_auth_headers)).json()["user_id"]
    sug = Suggestion(
        user_id=me,
        type="workout",
        body_text="30 min running",
        parsed_data={
            "log_type": "workout",
            "exercise_name": "running",
            "duration_minutes": 30,
        },
        status="pending",
    )
    db.add(sug)
    await db.flush()

    r = await client.post(f"/api/suggestions/{sug.id}/approve", headers=fitness_auth_headers)
    assert r.status_code == 200, r.text

    from sqlalchemy import select

    from app.domains.fitness.models import PhysicalFitnessLog

    log = (
        await db.execute(select(PhysicalFitnessLog).where(PhysicalFitnessLog.user_id == me))
    ).scalar_one()
    # Without weight set, calories_burned will be None (no_weight reason).
    # Key assertion: calorie_source is NOT 'user_declared' — i.e., we took the MET branch.
    assert log.calorie_source != "user_declared"
```

- [ ] **Step 2: Run tests to verify the user-declared one fails**

Run: `cd backend && pytest tests/domains/test_suggestions.py::test_approve_workout_with_user_declared_kcal_skips_met -v`
Expected: FAIL — current materializer ignores `calories_burned_user_declared`; calls `estimate_calories` which returns `(None, {"reason": "no_weight"})`, leaving `calories_burned=None`.

- [ ] **Step 3: Implement the user-declared branch in `_materialize_fitness`**

Edit `backend/app/domains/suggestions/service.py`. Replace the body of `_materialize_fitness` with:

```python
async def _materialize_fitness(
    db: AsyncSession, user_id: str, suggestion: Suggestion
) -> PhysicalFitnessLog:
    from app.domains.fitness.calories import estimate_calories

    parsed = suggestion.parsed_data
    record = PhysicalFitnessLog(
        user_id=user_id,
        source_id=suggestion.input_source_id,
        date=date.today(),
        log_type=parsed.get("log_type", "workout"),
        exercise_name=parsed.get("exercise_name"),
        duration_minutes=parsed.get("duration_minutes"),
        value=parsed.get("value"),
        unit=parsed.get("unit"),
        is_milestone=parsed.get("is_milestone", False),
        notes=parsed.get("notes"),
        status="confirmed",
    )

    user_kcal = parsed.get("calories_burned_user_declared")
    if user_kcal is not None:
        record.calories_burned = float(user_kcal)
        record.met_value = None
        record.calorie_source = "user_declared"
    else:
        cals, meta = await estimate_calories(db, user_id, record)
        record.calories_burned = cals
        record.met_value = meta.get("met")
        record.calorie_source = meta.get("source")

    db.add(record)
    return record
```

- [ ] **Step 4: Run both new tests**

Run: `cd backend && pytest tests/domains/test_suggestions.py::test_approve_workout_with_user_declared_kcal_skips_met tests/domains/test_suggestions.py::test_approve_workout_falls_back_to_met_when_no_user_kcal -v`
Expected: Both PASS.

- [ ] **Step 5: Run full suggestion suite to confirm no regressions**

Run: `cd backend && pytest tests/domains/test_suggestions.py -v`
Expected: All tests PASS.

- [ ] **Step 6: Commit**

```bash
git add backend/app/domains/suggestions/service.py backend/tests/domains/test_suggestions.py
git commit -m "feat(fitness): user-declared kcal short-circuits MET in workout materializer"
```

---

## Task 6: Capture-time preview — short-circuit on user-declared kcal

**Files:**
- Modify: `backend/app/domains/fitness/calories.py:62-118` (`preview_calories_from_parsed`)
- Test: `backend/tests/domains/test_fitness_calories.py`

- [ ] **Step 1: Check if test file exists**

Run: `ls backend/tests/domains/test_fitness_calories.py`
If it exists, append to it. If not, create it with the imports from `test_fitness_capture.py`.

- [ ] **Step 2: Write the failing test**

Add to `backend/tests/domains/test_fitness_calories.py` (create file if missing). If creating, start the file with:

```python
import pytest

from app.domains.fitness.calories import preview_calories_from_parsed


@pytest.fixture
async def sample_user_id(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "cal@e.com", "password": "p", "name": "Cal"},
    )
    return res.json()["user"]["id"]
```

Then append the test:

```python
async def test_preview_calories_short_circuits_on_user_declared(db, sample_user_id):
    """When parsed_data has calories_burned_user_declared, preview returns it directly
    without consulting MET tables or weight."""
    parsed = {
        "log_type": "workout",
        "exercise_name": "yoga",
        "calories_burned_user_declared": 250,
        # No duration_minutes, no weight set — would normally yield None.
    }
    out = await preview_calories_from_parsed(db, sample_user_id, parsed)
    assert out["calories_burned"] == 250
    assert out["met_value"] is None
    assert out["calorie_source"] == "user_declared"


async def test_preview_calories_uses_met_when_no_user_declared(db, sample_user_id):
    """Regression: existing MET path still runs when no user-declared kcal."""
    parsed = {
        "log_type": "workout",
        "exercise_name": "yoga",
        "duration_minutes": 30,
    }
    out = await preview_calories_from_parsed(db, sample_user_id, parsed)
    # Without weight set, calories_burned will be None — but calorie_source must not be user_declared.
    assert out.get("calorie_source") != "user_declared"
```

- [ ] **Step 3: Run test to verify it fails**

Run: `cd backend && pytest tests/domains/test_fitness_calories.py::test_preview_calories_short_circuits_on_user_declared -v`
Expected: FAIL — current `preview_calories_from_parsed` ignores `calories_burned_user_declared` and returns `calories_burned=None` (no weight, no MET row).

- [ ] **Step 4: Implement the short-circuit**

Edit `backend/app/domains/fitness/calories.py`. At the top of `preview_calories_from_parsed`, before any other logic, add:

```python
async def preview_calories_from_parsed(
    db: AsyncSession,
    user_id: str,
    parsed_data: dict,
) -> dict:
    """Compute a table-only calorie preview to embed in suggestion.parsed_data.

    Skips the AI fallback to keep capture fast — the AI call happens at
    materialization time. Returns the parsed_data dict augmented with
    calories_burned / met_value / calorie_source (all may be None).
    """
    user_kcal = parsed_data.get("calories_burned_user_declared")
    if user_kcal is not None:
        out = dict(parsed_data)
        out["calories_burned"] = float(user_kcal)
        out["met_value"] = None
        out["calorie_source"] = "user_declared"
        return out

    from sqlalchemy import select
    # ... rest of existing function unchanged
```

(Keep the entire existing body of the function below the new short-circuit — only insert the `if user_kcal is not None:` block at the top.)

- [ ] **Step 5: Run tests to verify both pass**

Run: `cd backend && pytest tests/domains/test_fitness_calories.py -v`
Expected: Both new tests PASS.

- [ ] **Step 6: Run full fitness test suite to confirm no regressions**

Run: `cd backend && pytest tests/domains/test_fitness_capture.py tests/domains/test_fitness.py -v`
Expected: All tests PASS.

- [ ] **Step 7: Commit**

```bash
git add backend/app/domains/fitness/calories.py backend/tests/domains/test_fitness_calories.py
git commit -m "feat(fitness): preview short-circuits on user-declared kcal"
```

---

## Task 7: Prompt — teach extraction prompt to recognize "N cal"

**Files:**
- Modify: `backend/app/ai/prompts.py:103-160` (`extraction_prompt`)
- Modify: `backend/app/ai/prompts.py:170-200` (`reparse_prompt`)
- Test: `backend/tests/ai/test_meal_extractor.py` (extend GOLDEN list with mocked-LLM cases)

- [ ] **Step 1: Add GOLDEN cases for user-declared kcal**

Edit `backend/tests/ai/test_meal_extractor.py`. Append to the `GOLDEN` list (before the closing `]`):

```python
    {
        "text": "Had 300 cal chips",
        "expected_meal": {
            "ingredient_names": ["chips"],
            "ingredient_kcal_user_declared": [300],
        },
    },
    {
        "text": "ate 200 cal almonds and 150 cal yogurt",
        "expected_meal": {
            "ingredient_names": ["almond", "yogurt"],
            "ingredient_kcal_user_declared": [200, 150],
        },
    },
```

Update `_stub_llm_for` so when `ingredient_kcal_user_declared` is provided, it's threaded into the stub:

```python
def _stub_llm_for(case: dict):
    expected = case["expected_meal"]
    kcal_list = expected.get("ingredient_kcal_user_declared") or [None] * len(
        expected["ingredient_names"]
    )
    item = ExtractedItem(
        type="meal",
        body_text=case["text"],
        parsed_data={
            "meal_type": expected.get("meal_type", "meal"),
            "meal_name": expected.get("meal_name"),
            "consumed_at_time": expected.get("consumed_at_time"),
            "is_cheat_meal": expected.get("is_cheat_meal", False),
            "ingredients": [
                {
                    "raw_text": n,
                    "name": n,
                    "qty": 1,
                    "unit": "serving" if k is not None else "piece",
                    **({"kcal_user_declared": k} if k is not None else {}),
                }
                for n, k in zip(expected["ingredient_names"], kcal_list, strict=False)
            ],
        },
    )
    llm = AsyncMock()
    llm.complete = AsyncMock(return_value=FullExtractionResult(items=[item]))
    return llm
```

Add an assertion to `test_meal_extractor_mocked` for kcal pass-through (after the existing assertions):

```python
@pytest.mark.parametrize("case", GOLDEN)
async def test_meal_extractor_mocked(case):
    llm = _stub_llm_for(case)
    extractor = MealExtractor(llm)
    out = await extractor.extract(case["text"])
    item = out.items[0]
    names = [i["name"] for i in item.parsed_data["ingredients"]]
    for expected in case["expected_meal"]["ingredient_names"]:
        assert any(expected in n for n in names), f"missing {expected} in {names}"
    if "is_cheat_meal" in case["expected_meal"]:
        assert item.parsed_data["is_cheat_meal"] == case["expected_meal"]["is_cheat_meal"]
    if "ingredient_kcal_user_declared" in case["expected_meal"]:
        actual_kcals = [i.get("kcal_user_declared") for i in item.parsed_data["ingredients"]]
        assert actual_kcals == case["expected_meal"]["ingredient_kcal_user_declared"]
```

- [ ] **Step 2: Run mocked tests to verify they pass**

Run: `cd backend && pytest tests/ai/test_meal_extractor.py::test_meal_extractor_mocked -v`
Expected: All cases PASS (the stub returns what we ask, so this just verifies the test scaffolding).

- [ ] **Step 3: Update the extraction prompt — meal ingredient rules**

Edit `backend/app/ai/prompts.py`. In `extraction_prompt`, locate the ingredient rules block (currently inside the meal section, lines ~120-130). Add a new bullet at the end of the ingredient rules:

Find:
```
        "    - food_hint helps unit conversion: tbsp of oil is 14g; tbsp of sugar is 12g. "
        "Set food_hint when the unit is ambiguous without context.\n"
        "    - Never fabricate ingredients the user did not mention.\n"
```

Replace with:
```
        "    - food_hint helps unit conversion: tbsp of oil is 14g; tbsp of sugar is 12g. "
        "Set food_hint when the unit is ambiguous without context.\n"
        "    - If the user states explicit calories for an ingredient "
        "('300 cal chips', 'had a 250 kcal protein bar', 'ate 400 calories of pasta'), "
        "set kcal_user_declared to that number. The user's stated value is the "
        "authoritative kcal — do not fabricate qty/unit to match. If qty/unit are "
        "not stated, use qty=1, unit='serving'.\n"
        "    - Examples: 'Had 300 cal chips' → ingredients=[{name:'chips', qty:1, "
        "unit:'serving', kcal_user_declared:300}]. "
        "'200 cal almonds and 150 cal yogurt' → 2 ingredients, each with its own "
        "kcal_user_declared.\n"
        "    - Never fabricate ingredients the user did not mention.\n"
```

- [ ] **Step 4: Update the extraction prompt — workout schema**

In the same `extraction_prompt`, locate the workout schema line (currently `"  - workout: {log_type, exercise_name, duration_minutes, value, unit, is_pr, notes}\n"`). Replace with:

```python
        "  - workout: {log_type, exercise_name, duration_minutes, value, unit, "
        "is_pr, calories_burned_user_declared, notes}\n"
        "    When the user states explicit calories burned ('burnt 250 cal in yoga', "
        "'ran 30 min, burned 400 calories'), set calories_burned_user_declared to "
        "that number. Still capture duration_minutes if stated. exercise_name is "
        "REQUIRED — if the user only says 'burnt 250 cal' with no activity, omit the "
        "workout entirely.\n"
```

- [ ] **Step 5: Mirror changes in `reparse_prompt`**

`reparse_prompt` references the extraction prompt schema. Locate the line in `reparse_prompt`:

```python
        "  For other types, see the extraction prompt schema.\n"
```

Replace with:

```python
        "  For other types, see the extraction prompt schema. In particular: "
        "ingredients support an optional kcal_user_declared field for "
        "explicit user-stated calories ('300 cal chips'); workouts support "
        "calories_burned_user_declared for 'burnt 250 cal in yoga'.\n"
```

- [ ] **Step 6: Run mocked extractor tests**

Run: `cd backend && pytest tests/ai/test_meal_extractor.py::test_meal_extractor_mocked -v`
Expected: All cases still PASS — prompt changes don't affect the mocked LLM, but they verify the prompt code still compiles.

- [ ] **Step 7: Run all backend tests**

Run: `cd backend && pytest tests/ -x --timeout=60`
Expected: All tests PASS.

- [ ] **Step 8: Commit**

```bash
git add backend/app/ai/prompts.py backend/tests/ai/test_meal_extractor.py
git commit -m "feat(ai): teach extraction prompt to recognize user-declared kcal"
```

---

## Task 8: End-to-end smoke through capture pipeline

**Files:**
- Test: `backend/tests/domains/test_fitness_capture.py`

- [ ] **Step 1: Write the failing test**

Append to `backend/tests/domains/test_fitness_capture.py`:

```python
async def test_capture_user_declared_meal_kcal_flows_to_suggestion(client, auth_headers):
    """End-to-end: 'Had 300 cal chips' → suggestion.parsed_data has kcal=300."""
    fake = FullExtractionResult(
        items=[
            ExtractedItem(
                type="meal",
                body_text="Had 300 cal chips",
                parsed_data={
                    "meal_type": "snack",
                    "meal_name": "chips",
                    "ingredients": [
                        {
                            "raw_text": "300 cal chips",
                            "name": "chips_xyz_unmatched",
                            "qty": 1,
                            "unit": "serving",
                            "kcal_user_declared": 300,
                        }
                    ],
                    "is_cheat_meal": False,
                },
            ),
        ]
    )
    with patch("app.ai.extraction.ExtractionEngine.run", AsyncMock(return_value=fake)):
        r = await client.post(
            "/api/fitness/capture",
            headers=auth_headers,
            json={"text": "Had 300 cal chips", "source_type": "fitness_page"},
        )
    assert r.status_code == 200, r.text
    body = r.json()
    sug = body["suggestions"][0]
    pd = sug["parsed_data"]
    assert pd["total_kcal"] == pytest.approx(300, abs=0.5)
    assert pd["ingredients"][0]["kcal_source"] == "user_declared"


async def test_capture_user_declared_workout_kcal_flows_to_suggestion(client, auth_headers):
    """End-to-end: 'Burnt 250 cal in yoga' → suggestion.parsed_data has calories_burned=250."""
    fake = FullExtractionResult(
        items=[
            ExtractedItem(
                type="workout",
                body_text="Burnt 250 cal in yoga",
                parsed_data={
                    "log_type": "workout",
                    "exercise_name": "yoga",
                    "calories_burned_user_declared": 250,
                },
            ),
        ]
    )
    with patch("app.ai.extraction.ExtractionEngine.run", AsyncMock(return_value=fake)):
        r = await client.post(
            "/api/fitness/capture",
            headers=auth_headers,
            json={"text": "Burnt 250 cal in yoga", "source_type": "fitness_page"},
        )
    assert r.status_code == 200, r.text
    body = r.json()
    sug = body["suggestions"][0]
    pd = sug["parsed_data"]
    assert pd["calories_burned"] == 250
    assert pd["calorie_source"] == "user_declared"
    assert pd["met_value"] is None
```

(Add `import pytest` at the top of the file if not already present.)

- [ ] **Step 2: Run tests**

Run: `cd backend && pytest tests/domains/test_fitness_capture.py -v`
Expected: All tests PASS, including the two new ones.

- [ ] **Step 3: Commit**

```bash
git add backend/tests/domains/test_fitness_capture.py
git commit -m "test(fitness): e2e capture flows user-declared kcal to suggestions"
```

---

## Task 9: Final verification

- [ ] **Step 1: Run full backend test suite**

Run: `cd backend && pytest tests/ --timeout=60`
Expected: All tests PASS.

- [ ] **Step 2: Run lint**

Run: `make lint`
Expected: No errors. If failures, run `make format` then `make lint` again.

- [ ] **Step 3: Manual smoke test (optional)**

Start the dev server: `make dev`. Hit `POST /api/fitness/capture` with body `{"text": "Had 300 cal chips", "source_type": "fitness_page"}`. Inspect the response and verify the suggestion's `parsed_data` contains `total_kcal=300` and `ingredients[0].kcal_source="user_declared"`. Repeat with `"Burnt 250 cal in yoga"` and verify `calories_burned=250`, `calorie_source="user_declared"`.

- [ ] **Step 4: Commit any final lint/format fixes**

```bash
git add -A
git diff --cached --stat
git commit -m "chore: lint fixes for direct-calorie capture"
```

(Skip if no changes.)

---

## Self-review notes

- **Spec coverage:** Tasks 1-7 implement schema, prompt, enrichment, materializer, preview. Task 8 verifies end-to-end. Task 9 is final verification.
- **Type consistency:** `kcal_user_declared` (ingredient field) and `calories_burned_user_declared` (workout parsed_data key) referenced consistently across tasks.
- **No placeholders:** Every step contains the actual code or command.
- **The `kcal_source` field** is added to enriched ingredient records in Task 2 and verified in Tasks 2, 3, 4, 8. Spec out-of-scope for UI is preserved.
