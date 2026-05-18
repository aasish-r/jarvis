# Ingredient Calorie Override Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let users correct LLM-estimated kcal on individual ingredient rows, with an optional "save as my food" toggle that persists per-100g macros into a user-scoped FoodItem so future LLM extractions resolve to the user's value.

**Architecture:** Reuses existing `upsert_user_correction` service via a new POST endpoint. Frontend extends `IngredientEditor` with an inline editable kcal input, an Edit button that opens an inline details panel (macros + save-as-my-food checkbox), and a "★ my food" source tag. No DB migration — `food_items` already supports user-scoped entries.

**Tech Stack:** FastAPI + SQLAlchemy (backend), React 19 + TypeScript + Vitest (frontend), pytest (backend tests).

**Spec:** `docs/superpowers/specs/2026-05-18-ingredient-calorie-override-design.md`

---

## File Structure

**Backend — modify:**
- `backend/app/domains/foods/schemas.py` — add `UserCorrectionRequest`.
- `backend/app/domains/foods/router.py` — add `POST /user-correction` route.
- `backend/tests/domains/test_food_items.py` — add tests for the new endpoint.

**Frontend — create:**
- `frontend/src/components/IngredientDetailsPanel.tsx` — inline expanded panel with macro inputs + save-as-my-food checkbox.

**Frontend — modify:**
- `frontend/src/api/foods.ts` — add `saveUserFoodCorrection` helper.
- `frontend/src/types/api.ts` — add `UserCorrectionRequest` type.
- `frontend/src/components/IngredientEditor.tsx` — replace static kcal span with inline kcal input, Edit button, expandable panel, "★ my food" tag.
- `frontend/src/__tests__/components/IngredientEditor.test.tsx` — add tests for inline kcal edit, panel open/save/cancel, source tag, save-as-my-food API call, disabled-when-no-grams.

**Frontend — create:**
- `frontend/src/__tests__/components/IngredientDetailsPanel.test.tsx` — focused tests for the panel component.

---

## Task 1: Backend — UserCorrectionRequest schema

**Files:**
- Modify: `backend/app/domains/foods/schemas.py`

- [ ] **Step 1: Add the request schema**

Append to `backend/app/domains/foods/schemas.py`:

```python
from pydantic import BaseModel, Field


class UserCorrectionRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    kcal_per_100g: float = Field(ge=0)
    protein_g_per_100g: float | None = Field(default=None, ge=0)
    carbs_g_per_100g: float | None = Field(default=None, ge=0)
    fat_g_per_100g: float | None = Field(default=None, ge=0)
    fiber_g_per_100g: float | None = Field(default=None, ge=0)
```

Note: the existing file already imports `BaseModel`. Add `Field` to that import. Do not duplicate the `BaseModel` import.

- [ ] **Step 2: Verify import compiles**

Run: `cd backend && source venv/bin/activate && python -c "from app.domains.foods.schemas import UserCorrectionRequest; print(UserCorrectionRequest.model_fields.keys())"`
Expected: `dict_keys(['name', 'kcal_per_100g', 'protein_g_per_100g', 'carbs_g_per_100g', 'fat_g_per_100g', 'fiber_g_per_100g'])`

- [ ] **Step 3: Commit**

```bash
git add backend/app/domains/foods/schemas.py
git commit -m "feat(foods): add UserCorrectionRequest schema"
```

---

## Task 2: Backend — failing tests for the new endpoint

**Files:**
- Modify: `backend/tests/domains/test_food_items.py`

- [ ] **Step 1: Append the new tests**

Append to `backend/tests/domains/test_food_items.py`:

```python
async def test_user_correction_inserts_new_food(client, auth_headers, db):
    me = (await client.get("/api/profile", headers=auth_headers)).json()["user_id"]
    payload = {
        "name": "cow milk",
        "kcal_per_100g": 42,
        "protein_g_per_100g": 3.4,
        "carbs_g_per_100g": 5.0,
        "fat_g_per_100g": 1.0,
        "fiber_g_per_100g": 0,
    }
    r = await client.post(
        "/api/fitness/foods/user-correction", json=payload, headers=auth_headers
    )
    assert r.status_code == 200
    body = r.json()
    assert body["name"] == "cow milk"
    assert body["kcal_per_100g"] == 42
    assert body["source"] == "user"
    assert body["created_by"] == me


async def test_user_correction_updates_existing_user_food(client, auth_headers, db):
    me = (await client.get("/api/profile", headers=auth_headers)).json()["user_id"]
    first = await client.post(
        "/api/fitness/foods/user-correction",
        json={"name": "cow milk", "kcal_per_100g": 67},
        headers=auth_headers,
    )
    second = await client.post(
        "/api/fitness/foods/user-correction",
        json={"name": "cow milk", "kcal_per_100g": 42},
        headers=auth_headers,
    )
    assert first.status_code == 200
    assert second.status_code == 200
    # Same row updated, not duplicated
    assert first.json()["id"] == second.json()["id"]
    assert second.json()["kcal_per_100g"] == 42
    assert second.json()["created_by"] == me


async def test_user_correction_does_not_overwrite_other_users_food(
    client, auth_headers, db
):
    # Seed a user-scoped food owned by a different user
    from app.core.models import User
    other = User(email="other@e.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    other_food = FoodItem(
        name="cow milk",
        name_normalized="cow milk",
        aliases=[],
        kcal_per_100g=99,
        source="user",
        confidence="high",
        created_by=other.id,
    )
    db.add(other_food)
    await db.flush()

    r = await client.post(
        "/api/fitness/foods/user-correction",
        json={"name": "cow milk", "kcal_per_100g": 42},
        headers=auth_headers,
    )
    assert r.status_code == 200
    assert r.json()["id"] != other_food.id
    # Other user's food unchanged
    await db.refresh(other_food)
    assert other_food.kcal_per_100g == 99


async def test_user_correction_requires_auth(client):
    r = await client.post(
        "/api/fitness/foods/user-correction",
        json={"name": "cow milk", "kcal_per_100g": 42},
    )
    assert r.status_code in (401, 403)


async def test_user_correction_rejects_negative_kcal(client, auth_headers):
    r = await client.post(
        "/api/fitness/foods/user-correction",
        json={"name": "cow milk", "kcal_per_100g": -1},
        headers=auth_headers,
    )
    assert r.status_code == 422


async def test_user_correction_rejects_empty_name(client, auth_headers):
    r = await client.post(
        "/api/fitness/foods/user-correction",
        json={"name": "", "kcal_per_100g": 42},
        headers=auth_headers,
    )
    assert r.status_code == 422
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && source venv/bin/activate && pytest tests/domains/test_food_items.py -v -k user_correction`
Expected: FAIL — all 6 tests fail with 404 (route not yet defined) or AttributeError. Pydantic-validation tests fail with 404 too because the route doesn't exist yet.

- [ ] **Step 3: Commit**

```bash
git add backend/tests/domains/test_food_items.py
git commit -m "test(foods): add user-correction endpoint tests"
```

---

## Task 3: Backend — implement the endpoint

**Files:**
- Modify: `backend/app/domains/foods/router.py`

- [ ] **Step 1: Add the route**

Replace `backend/app/domains/foods/router.py` with:

```python
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.foods.schemas import (
    FoodItemResponse,
    FoodSearchResponse,
    UserCorrectionRequest,
)
from app.domains.foods.service import search_foods, upsert_user_correction

router = APIRouter(prefix="/api/fitness/foods", tags=["foods"])


@router.get("/search", response_model=FoodSearchResponse)
async def search_foods_route(
    q: str = Query(..., min_length=1),
    limit: int = Query(10, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rows = await search_foods(db, current_user.id, q, limit=limit)
    return FoodSearchResponse(items=[FoodItemResponse.model_validate(r) for r in rows])


@router.post("/user-correction", response_model=FoodItemResponse)
async def upsert_user_correction_route(
    payload: UserCorrectionRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    food = await upsert_user_correction(
        db,
        current_user.id,
        payload.name,
        payload.kcal_per_100g,
        payload.protein_g_per_100g,
        payload.carbs_g_per_100g,
        payload.fat_g_per_100g,
        payload.fiber_g_per_100g,
    )
    return FoodItemResponse.model_validate(food)
```

- [ ] **Step 2: Run tests to verify they pass**

Run: `cd backend && source venv/bin/activate && pytest tests/domains/test_food_items.py -v -k user_correction`
Expected: PASS — all 6 user_correction tests pass.

- [ ] **Step 3: Run the full foods test file to ensure no regression**

Run: `cd backend && source venv/bin/activate && pytest tests/domains/test_food_items.py -v`
Expected: PASS — all tests in the file pass.

- [ ] **Step 4: Lint**

Run: `make lint`
Expected: clean exit (no ruff or eslint errors).

- [ ] **Step 5: Commit**

```bash
git add backend/app/domains/foods/router.py
git commit -m "feat(foods): POST /user-correction endpoint"
```

---

## Task 4: Frontend — types and API helper

**Files:**
- Modify: `frontend/src/types/api.ts`
- Modify: `frontend/src/api/foods.ts`

- [ ] **Step 1: Add the request type**

Append to `frontend/src/types/api.ts` (after the `FoodsSearchResponse` interface around line 455):

```ts
export interface UserCorrectionRequest {
  name: string;
  kcal_per_100g: number;
  protein_g_per_100g?: number | null;
  carbs_g_per_100g?: number | null;
  fat_g_per_100g?: number | null;
  fiber_g_per_100g?: number | null;
}
```

- [ ] **Step 2: Add the API helper**

Replace `frontend/src/api/foods.ts` with:

```ts
import type { FoodItem, FoodsSearchResponse, UserCorrectionRequest } from "../types/api";
import api from "./client";

export async function searchFoods(
  q: string,
  limit = 10,
): Promise<FoodsSearchResponse> {
  const res = await api.get<FoodsSearchResponse>("/fitness/foods/search", {
    params: { q, limit },
  });
  return res.data;
}

export async function saveUserFoodCorrection(
  payload: UserCorrectionRequest,
): Promise<FoodItem> {
  const res = await api.post<FoodItem>("/fitness/foods/user-correction", payload);
  return res.data;
}
```

- [ ] **Step 3: Type-check**

Run: `cd frontend && npx tsc --noEmit`
Expected: no errors.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/types/api.ts frontend/src/api/foods.ts
git commit -m "feat(foods): saveUserFoodCorrection api helper"
```

---

## Task 5: Frontend — IngredientDetailsPanel component (TDD)

**Files:**
- Create: `frontend/src/components/IngredientDetailsPanel.tsx`
- Create: `frontend/src/__tests__/components/IngredientDetailsPanel.test.tsx`

The panel is a presentational component. It receives the row, lets the user edit macros and toggle save-as-my-food, and on Save calls one of two callbacks: `onSave({ rowPatch, saveAsMyFood })`. On Cancel it calls `onCancel()`. It does NOT call any API directly — the parent owns that.

- [ ] **Step 1: Write the failing tests**

Create `frontend/src/__tests__/components/IngredientDetailsPanel.test.tsx`:

```tsx
import { render, screen, fireEvent } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { IngredientDetailsPanel } from "../../components/IngredientDetailsPanel";
import type { MealIngredient } from "../../types/api";

function ing(over: Partial<MealIngredient> = {}): MealIngredient {
  return {
    food_item_id: null,
    raw_text: "100ml cow milk",
    name: "cow milk",
    qty: 100,
    unit: "ml",
    grams_equivalent: 100,
    kcal: 67,
    protein_g: 3.4,
    carbs_g: 5.0,
    fat_g: 1.0,
    fiber_g: 0,
    confidence: "medium",
    source: "llm",
    ...over,
  };
}

describe("IngredientDetailsPanel", () => {
  it("populates macro inputs from the row", () => {
    render(
      <IngredientDetailsPanel
        row={ing()}
        onSave={vi.fn()}
        onCancel={vi.fn()}
      />,
    );
    expect(screen.getByLabelText(/protein/i)).toHaveValue(3.4);
    expect(screen.getByLabelText(/carbs/i)).toHaveValue(5);
    expect(screen.getByLabelText(/fat/i)).toHaveValue(1);
    expect(screen.getByLabelText(/fiber/i)).toHaveValue(0);
  });

  it("save-as-my-food checkbox is unchecked by default", () => {
    render(
      <IngredientDetailsPanel
        row={ing()}
        onSave={vi.fn()}
        onCancel={vi.fn()}
      />,
    );
    expect(screen.getByLabelText(/save these values/i)).not.toBeChecked();
  });

  it("save-as-my-food disabled when grams_equivalent is null", () => {
    render(
      <IngredientDetailsPanel
        row={ing({ grams_equivalent: null })}
        onSave={vi.fn()}
        onCancel={vi.fn()}
      />,
    );
    expect(screen.getByLabelText(/save these values/i)).toBeDisabled();
  });

  it("save-as-my-food disabled when grams_equivalent is 0", () => {
    render(
      <IngredientDetailsPanel
        row={ing({ grams_equivalent: 0 })}
        onSave={vi.fn()}
        onCancel={vi.fn()}
      />,
    );
    expect(screen.getByLabelText(/save these values/i)).toBeDisabled();
  });

  it("Save fires onSave with edited macros and saveAsMyFood=false by default", () => {
    const onSave = vi.fn();
    render(
      <IngredientDetailsPanel row={ing()} onSave={onSave} onCancel={vi.fn()} />,
    );
    fireEvent.change(screen.getByLabelText(/protein/i), { target: { value: "4.2" } });
    fireEvent.click(screen.getByRole("button", { name: /^save$/i }));
    expect(onSave).toHaveBeenCalledWith({
      rowPatch: {
        protein_g: 4.2,
        carbs_g: 5.0,
        fat_g: 1.0,
        fiber_g: 0,
      },
      saveAsMyFood: false,
    });
  });

  it("Save with checkbox on fires onSave with saveAsMyFood=true", () => {
    const onSave = vi.fn();
    render(
      <IngredientDetailsPanel row={ing()} onSave={onSave} onCancel={vi.fn()} />,
    );
    fireEvent.click(screen.getByLabelText(/save these values/i));
    fireEvent.click(screen.getByRole("button", { name: /^save$/i }));
    expect(onSave.mock.calls[0][0].saveAsMyFood).toBe(true);
  });

  it("Cancel fires onCancel only, no onSave", () => {
    const onSave = vi.fn();
    const onCancel = vi.fn();
    render(
      <IngredientDetailsPanel row={ing()} onSave={onSave} onCancel={onCancel} />,
    );
    fireEvent.click(screen.getByRole("button", { name: /cancel/i }));
    expect(onCancel).toHaveBeenCalled();
    expect(onSave).not.toHaveBeenCalled();
  });

  it("empty macro input is treated as null", () => {
    const onSave = vi.fn();
    render(
      <IngredientDetailsPanel row={ing()} onSave={onSave} onCancel={vi.fn()} />,
    );
    const fiber = screen.getByLabelText(/fiber/i);
    fireEvent.change(fiber, { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: /^save$/i }));
    expect(onSave.mock.calls[0][0].rowPatch.fiber_g).toBeNull();
  });

  it("checkbox label includes the row's food name", () => {
    render(
      <IngredientDetailsPanel
        row={ing({ name: "cow milk" })}
        onSave={vi.fn()}
        onCancel={vi.fn()}
      />,
    );
    expect(screen.getByText(/"cow milk"/)).toBeInTheDocument();
  });
});
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd frontend && npm test -- --run IngredientDetailsPanel.test`
Expected: FAIL — module `../../components/IngredientDetailsPanel` not found.

- [ ] **Step 3: Implement the component**

Create `frontend/src/components/IngredientDetailsPanel.tsx`:

```tsx
import { useState } from "react";
import type { MealIngredient } from "../types/api";

export interface DetailsPanelSaveArgs {
  rowPatch: {
    protein_g: number | null;
    carbs_g: number | null;
    fat_g: number | null;
    fiber_g: number | null;
  };
  saveAsMyFood: boolean;
}

interface Props {
  row: MealIngredient;
  onSave: (args: DetailsPanelSaveArgs) => void;
  onCancel: () => void;
}

function toNullableNumber(s: string): number | null {
  if (s.trim() === "") return null;
  const n = Number(s);
  return Number.isFinite(n) ? n : null;
}

function fmt(n: number | null): string {
  return n == null ? "" : String(n);
}

export function IngredientDetailsPanel({ row, onSave, onCancel }: Props) {
  const [protein, setProtein] = useState(fmt(row.protein_g));
  const [carbs, setCarbs] = useState(fmt(row.carbs_g));
  const [fat, setFat] = useState(fmt(row.fat_g));
  const [fiber, setFiber] = useState(fmt(row.fiber_g));
  const [saveAsMyFood, setSaveAsMyFood] = useState(false);

  const canSaveAsMyFood =
    row.grams_equivalent != null && row.grams_equivalent > 0;

  const handleSave = () => {
    onSave({
      rowPatch: {
        protein_g: toNullableNumber(protein),
        carbs_g: toNullableNumber(carbs),
        fat_g: toNullableNumber(fat),
        fiber_g: toNullableNumber(fiber),
      },
      saveAsMyFood: saveAsMyFood && canSaveAsMyFood,
    });
  };

  return (
    <div className="mt-2 mb-3 p-3 rounded border border-border-subtle bg-bg-card">
      <div className="grid grid-cols-4 gap-3 mb-3">
        <label className="flex flex-col text-xs text-text-muted">
          Protein g
          <input
            type="number"
            step="0.1"
            className="mt-1 px-2 py-1 text-sm border border-border-subtle rounded"
            value={protein}
            onChange={(e) => setProtein(e.target.value)}
            aria-label="Protein g"
          />
        </label>
        <label className="flex flex-col text-xs text-text-muted">
          Carbs g
          <input
            type="number"
            step="0.1"
            className="mt-1 px-2 py-1 text-sm border border-border-subtle rounded"
            value={carbs}
            onChange={(e) => setCarbs(e.target.value)}
            aria-label="Carbs g"
          />
        </label>
        <label className="flex flex-col text-xs text-text-muted">
          Fat g
          <input
            type="number"
            step="0.1"
            className="mt-1 px-2 py-1 text-sm border border-border-subtle rounded"
            value={fat}
            onChange={(e) => setFat(e.target.value)}
            aria-label="Fat g"
          />
        </label>
        <label className="flex flex-col text-xs text-text-muted">
          Fiber g
          <input
            type="number"
            step="0.1"
            className="mt-1 px-2 py-1 text-sm border border-border-subtle rounded"
            value={fiber}
            onChange={(e) => setFiber(e.target.value)}
            aria-label="Fiber g"
          />
        </label>
      </div>

      <label
        className="flex items-center gap-2 text-xs text-text-muted mb-3"
        title={
          canSaveAsMyFood ? undefined : "Need a gram equivalent to save"
        }
      >
        <input
          type="checkbox"
          checked={saveAsMyFood}
          disabled={!canSaveAsMyFood}
          onChange={(e) => setSaveAsMyFood(e.target.checked)}
          aria-label={`Save these values as my "${row.name}"`}
        />
        <span>
          Save these values as my <strong>"{row.name}"</strong> — used for future logs
        </span>
      </label>

      <div className="flex justify-end gap-2">
        <button
          type="button"
          onClick={onCancel}
          className="px-3 py-1 text-xs text-text-muted hover:text-text-primary"
        >
          Cancel
        </button>
        <button
          type="button"
          onClick={handleSave}
          className="px-3 py-1 text-xs rounded bg-bg-chip hover:bg-bg-card border border-border-subtle"
        >
          Save
        </button>
      </div>
    </div>
  );
}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd frontend && npm test -- --run IngredientDetailsPanel.test`
Expected: PASS — all 9 tests pass.

- [ ] **Step 5: Type-check and lint**

Run: `cd frontend && npx tsc --noEmit && npx eslint src/components/IngredientDetailsPanel.tsx src/__tests__/components/IngredientDetailsPanel.test.tsx`
Expected: clean exit.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/components/IngredientDetailsPanel.tsx frontend/src/__tests__/components/IngredientDetailsPanel.test.tsx
git commit -m "feat(IngredientDetailsPanel): macro edit + save-as-my-food panel"
```

---

## Task 6: Frontend — failing tests for IngredientEditor changes

**Files:**
- Modify: `frontend/src/__tests__/components/IngredientEditor.test.tsx`

- [ ] **Step 1: Add the new tests**

Append to `frontend/src/__tests__/components/IngredientEditor.test.tsx` (inside the existing `describe("IngredientEditor", ...)` block):

```tsx
  it("inline kcal blur fires onChange with new kcal and user_edited", () => {
    const onChange = vi.fn();
    render(
      wrap(<IngredientEditor ingredients={[ing()]} onChange={onChange} />),
    );
    const kcal = screen.getByLabelText(/kcal/i);
    fireEvent.change(kcal, { target: { value: "180" } });
    fireEvent.blur(kcal);
    const last = onChange.mock.calls.at(-1)![0] as MealIngredient[];
    expect(last[0].kcal).toBe(180);
    expect(last[0].user_edited).toBe(true);
  });

  it("inline kcal rejects negative values", () => {
    const onChange = vi.fn();
    render(
      wrap(<IngredientEditor ingredients={[ing()]} onChange={onChange} />),
    );
    const kcal = screen.getByLabelText(/kcal/i);
    fireEvent.change(kcal, { target: { value: "-10" } });
    fireEvent.blur(kcal);
    // No onChange beyond pre-existing ones from the row's mount
    const last = onChange.mock.calls.at(-1);
    if (last) {
      const rows = last[0] as MealIngredient[];
      expect(rows[0].kcal).toBeGreaterThanOrEqual(0);
    }
  });

  it("renders '★ my food' tag for user-source rows", () => {
    render(
      wrap(
        <IngredientEditor
          ingredients={[ing({ source: "user", food_item_id: "uf1" })]}
          onChange={vi.fn()}
        />,
      ),
    );
    expect(screen.getByText(/★ my food/i)).toBeInTheDocument();
  });

  it("renders source label for non-user rows", () => {
    render(wrap(<IngredientEditor ingredients={[ing()]} onChange={vi.fn()} />));
    expect(screen.getByText(/^seed$/i)).toBeInTheDocument();
    expect(screen.queryByText(/★ my food/i)).not.toBeInTheDocument();
  });

  it("clicking Edit opens the details panel for that row only", () => {
    render(
      wrap(
        <IngredientEditor
          ingredients={[ing({ name: "cow milk" }), ing({ name: "paneer" })]}
          onChange={vi.fn()}
        />,
      ),
    );
    const editButtons = screen.getAllByRole("button", { name: /edit/i });
    fireEvent.click(editButtons[0]);
    // Panel for first row visible
    expect(screen.getByText(/"cow milk"/)).toBeInTheDocument();
    // Second row's panel not yet open
    expect(screen.queryByText(/"paneer"/)).not.toBeInTheDocument();
  });

  it("opening another row's panel collapses the first", () => {
    render(
      wrap(
        <IngredientEditor
          ingredients={[ing({ name: "cow milk" }), ing({ name: "paneer" })]}
          onChange={vi.fn()}
        />,
      ),
    );
    const editButtons = screen.getAllByRole("button", { name: /edit/i });
    fireEvent.click(editButtons[0]);
    fireEvent.click(editButtons[1]);
    expect(screen.queryByText(/"cow milk"/)).not.toBeInTheDocument();
    expect(screen.getByText(/"paneer"/)).toBeInTheDocument();
  });

  it("panel Save without checkbox calls onChange and does not call API", async () => {
    const { saveUserFoodCorrection } = await import("../../api/foods");
    const onChange = vi.fn();
    render(
      wrap(<IngredientEditor ingredients={[ing()]} onChange={onChange} />),
    );
    fireEvent.click(screen.getByRole("button", { name: /edit/i }));
    fireEvent.change(screen.getByLabelText(/protein/i), {
      target: { value: "42" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^save$/i }));
    const last = onChange.mock.calls.at(-1)![0] as MealIngredient[];
    expect(last[0].protein_g).toBe(42);
    expect(saveUserFoodCorrection).not.toHaveBeenCalled();
  });

  it("panel Save with checkbox posts per-100g derived values", async () => {
    const { saveUserFoodCorrection } = await import("../../api/foods");
    const onChange = vi.fn();
    // 200g paneer at 216 kcal → 108 kcal/100g
    render(
      wrap(
        <IngredientEditor
          ingredients={[
            ing({
              name: "paneer",
              grams_equivalent: 200,
              kcal: 216,
              protein_g: 36,
              carbs_g: 5,
              fat_g: 8,
              fiber_g: 0,
            }),
          ]}
          onChange={onChange}
        />,
      ),
    );
    fireEvent.click(screen.getByRole("button", { name: /edit/i }));
    fireEvent.click(screen.getByLabelText(/save these values/i));
    fireEvent.click(screen.getByRole("button", { name: /^save$/i }));
    expect(saveUserFoodCorrection).toHaveBeenCalledWith({
      name: "paneer",
      kcal_per_100g: 108,
      protein_g_per_100g: 18,
      carbs_g_per_100g: 2.5,
      fat_g_per_100g: 4,
      fiber_g_per_100g: 0,
    });
  });

  it("panel Cancel does not fire onChange", () => {
    const onChange = vi.fn();
    render(
      wrap(<IngredientEditor ingredients={[ing()]} onChange={onChange} />),
    );
    onChange.mockClear();
    fireEvent.click(screen.getByRole("button", { name: /edit/i }));
    fireEvent.change(screen.getByLabelText(/protein/i), {
      target: { value: "42" },
    });
    fireEvent.click(screen.getByRole("button", { name: /cancel/i }));
    expect(onChange).not.toHaveBeenCalled();
  });

  it("after successful save-as-my-food, row source flips to user", async () => {
    const { saveUserFoodCorrection } = await import("../../api/foods");
    (saveUserFoodCorrection as unknown as ReturnType<typeof vi.fn>).mockResolvedValueOnce({
      id: "newuf",
      name: "cow milk",
      serving_weight_g: 100,
      kcal_per_100g: 42,
      protein_g_per_100g: 3.4,
      carbs_g_per_100g: 5,
      fat_g_per_100g: 1,
      fiber_g_per_100g: 0,
      source: "user",
      confidence: "high",
      created_by: "u1",
    });
    const onChange = vi.fn();
    render(
      wrap(
        <IngredientEditor
          ingredients={[ing({ name: "cow milk", food_item_id: null, source: "llm" })]}
          onChange={onChange}
        />,
      ),
    );
    fireEvent.click(screen.getByRole("button", { name: /edit/i }));
    fireEvent.click(screen.getByLabelText(/save these values/i));
    fireEvent.click(screen.getByRole("button", { name: /^save$/i }));
    // Wait for the async save to settle
    await screen.findByText(/★ my food/i);
    const last = onChange.mock.calls.at(-1)![0] as MealIngredient[];
    expect(last[0].food_item_id).toBe("newuf");
    expect(last[0].source).toBe("user");
  });
```

Also extend the mock at the top of the file to include `saveUserFoodCorrection`:

```tsx
vi.mock("../../api/foods", () => ({
  searchFoods: vi.fn(async () => ({ items: [] })),
  saveUserFoodCorrection: vi.fn(async () => ({
    id: "uf1",
    name: "cow milk",
    serving_weight_g: 100,
    kcal_per_100g: 42,
    protein_g_per_100g: 3.4,
    carbs_g_per_100g: 5,
    fat_g_per_100g: 1,
    fiber_g_per_100g: 0,
    source: "user",
    confidence: "high",
    created_by: "u1",
  })),
}));
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd frontend && npm test -- --run IngredientEditor.test`
Expected: FAIL — many of the new tests fail because the inline kcal input, Edit button, source tag, and panel integration don't exist yet. Pre-existing tests still pass.

- [ ] **Step 3: Commit**

```bash
git add frontend/src/__tests__/components/IngredientEditor.test.tsx
git commit -m "test(IngredientEditor): inline kcal, panel, save-as-my-food"
```

---

## Task 7: Frontend — implement IngredientEditor changes

**Files:**
- Modify: `frontend/src/components/IngredientEditor.tsx`

- [ ] **Step 1: Replace IngredientEditor with the extended version**

Replace the entire contents of `frontend/src/components/IngredientEditor.tsx` with:

```tsx
import { useState } from "react";
import { useFoodsSearch } from "../hooks/useFoodsSearch";
import { formatAmount, parseAmount } from "../lib/amount";
import { saveUserFoodCorrection } from "../api/foods";
import type { MealIngredient } from "../types/api";
import {
  IngredientDetailsPanel,
  type DetailsPanelSaveArgs,
} from "./IngredientDetailsPanel";

interface Props {
  ingredients: MealIngredient[];
  onChange: (next: MealIngredient[]) => void;
}

export function IngredientEditor({ ingredients, onChange }: Props) {
  const [errors, setErrors] = useState<Record<number, string>>({});
  const [activeNameRow, setActiveNameRow] = useState<number | null>(null);
  const [nameQuery, setNameQuery] = useState("");
  const { data: foodResults } = useFoodsSearch(nameQuery);
  const [override, setOverride] = useState<MealIngredient[] | null>(null);
  const [expandedRow, setExpandedRow] = useState<number | null>(null);
  const current =
    override && override.length >= ingredients.length ? override : ingredients;

  const emit = (next: MealIngredient[]) => {
    setOverride(next);
    onChange(next);
  };

  const updateRow = (i: number, patch: Partial<MealIngredient>) => {
    const next = current.map((row, idx) =>
      idx === i ? { ...row, ...patch } : row,
    );
    emit(next);
  };

  const handleAmountBlur = (i: number, value: string) => {
    const parsed = parseAmount(value);
    if (!parsed) {
      setErrors((p) => ({ ...p, [i]: "Try '200g' or '1 tbsp'" }));
      return;
    }
    setErrors((p) => {
      const next = { ...p };
      delete next[i];
      return next;
    });
    updateRow(i, { qty: parsed.qty, unit: parsed.unit, user_edited: true });
  };

  const handleKcalBlur = (i: number, value: string) => {
    const parsed = Number(value);
    if (!Number.isFinite(parsed) || parsed < 0) return;
    updateRow(i, { kcal: parsed, user_edited: true });
  };

  const handlePanelSave = async (i: number, args: DetailsPanelSaveArgs) => {
    const row = current[i];
    const patched: MealIngredient = {
      ...row,
      ...args.rowPatch,
      user_edited: true,
    };
    let next = current.map((r, idx) => (idx === i ? patched : r));
    emit(next);
    setExpandedRow(null);

    if (args.saveAsMyFood && row.grams_equivalent && row.grams_equivalent > 0) {
      const factor = 100 / row.grams_equivalent;
      const scale = (v: number | null): number | null =>
        v == null ? null : v * factor;
      try {
        const food = await saveUserFoodCorrection({
          name: row.name,
          kcal_per_100g: row.kcal * factor,
          protein_g_per_100g: scale(args.rowPatch.protein_g),
          carbs_g_per_100g: scale(args.rowPatch.carbs_g),
          fat_g_per_100g: scale(args.rowPatch.fat_g),
          fiber_g_per_100g: scale(args.rowPatch.fiber_g),
        });
        next = next.map((r, idx) =>
          idx === i
            ? { ...r, food_item_id: food.id, source: "user" as const }
            : r,
        );
        emit(next);
      } catch {
        // Row edits already applied locally; surface a soft notice via console
        // until a toast system is wired up here.
        console.warn("save-as-my-food failed");
      }
    }
  };

  const addRow = () => {
    emit([
      ...current,
      {
        food_item_id: null,
        raw_text: "",
        name: "",
        qty: 1,
        unit: "piece",
        grams_equivalent: null,
        kcal: 0,
        protein_g: null,
        carbs_g: null,
        fat_g: null,
        fiber_g: null,
        confidence: "low",
        source: "user",
        user_edited: true,
      },
    ]);
  };

  const removeRow = (i: number) => {
    emit(current.filter((_, idx) => idx !== i));
    if (expandedRow === i) setExpandedRow(null);
  };

  return (
    <div className="space-y-2 mt-3">
      {current.map((row, i) => (
        <div key={i}>
          <div className="grid grid-cols-12 gap-2 items-center">
            <input
              className="col-span-3 text-sm px-2 py-1 border border-border-subtle rounded"
              defaultValue={row.name}
              onFocus={() => {
                setActiveNameRow(i);
                setNameQuery(row.name);
              }}
              onChange={(e) => setNameQuery(e.target.value)}
              onBlur={(e) =>
                updateRow(i, { name: e.target.value, user_edited: true })
              }
              aria-label="Food name"
            />
            {activeNameRow === i && nameQuery.length > 0 && (
              <ul className="col-span-12 -mt-1 border border-border-subtle bg-bg-card rounded shadow-floating text-xs">
                {(foodResults?.items ?? []).map((f) => (
                  <li
                    key={f.id}
                    className="px-2 py-1 hover:bg-bg-chip cursor-pointer"
                    onMouseDown={() => {
                      updateRow(i, { name: f.name, food_item_id: f.id });
                      setActiveNameRow(null);
                    }}
                  >
                    {f.name}
                  </li>
                ))}
                {(foodResults?.items ?? []).length === 0 && (
                  <li
                    className="px-2 py-1 italic text-text-muted cursor-pointer"
                    onMouseDown={() => {
                      updateRow(i, {
                        name: nameQuery,
                        source: "user",
                        food_item_id: null,
                      });
                      setActiveNameRow(null);
                    }}
                  >
                    + Add as new food
                  </li>
                )}
              </ul>
            )}
            <input
              className="col-span-2 text-sm px-2 py-1 border border-border-subtle rounded"
              defaultValue={formatAmount(row.qty, row.unit)}
              onBlur={(e) => handleAmountBlur(i, e.target.value)}
              aria-label="Amount"
            />
            <input
              type="number"
              step="1"
              min="0"
              className="col-span-2 text-sm px-2 py-1 border border-border-subtle rounded text-right"
              defaultValue={row.kcal}
              onBlur={(e) => handleKcalBlur(i, e.target.value)}
              aria-label="kcal"
              key={`kcal-${i}-${row.kcal}`}
            />
            <span className="col-span-2 text-xs text-text-muted">
              {row.source === "user" ? (
                <span className="text-accent-yellow">★ my food</span>
              ) : (
                row.source
              )}
            </span>
            <button
              type="button"
              onClick={() =>
                setExpandedRow((cur) => (cur === i ? null : i))
              }
              className="col-span-1 text-xs text-text-muted hover:text-text-primary border border-border-subtle rounded px-2 py-1"
            >
              Edit
            </button>
            <button
              type="button"
              onClick={() => removeRow(i)}
              className="col-span-2 text-xs text-text-dim hover:text-accent-red"
              aria-label="Remove"
            >
              Remove
            </button>
            {errors[i] && (
              <p className="col-span-12 text-xs italic text-text-muted">
                {errors[i]}
              </p>
            )}
          </div>
          {expandedRow === i && (
            <IngredientDetailsPanel
              row={row}
              onSave={(args) => handlePanelSave(i, args)}
              onCancel={() => setExpandedRow(null)}
            />
          )}
        </div>
      ))}
      <button
        type="button"
        onClick={addRow}
        className="text-xs text-text-muted hover:text-text-primary"
      >
        + Add ingredient
      </button>
    </div>
  );
}
```

- [ ] **Step 2: Run IngredientEditor tests to verify all pass**

Run: `cd frontend && npm test -- --run IngredientEditor.test`
Expected: PASS — all original tests still pass; all new tests pass.

- [ ] **Step 3: Run the full frontend test suite to catch regressions**

Run: `cd frontend && npm test -- --run`
Expected: PASS — full suite green. Pay particular attention to PendingMealCard and DayMealsList tests, which embed IngredientEditor.

- [ ] **Step 4: Type-check and lint**

Run: `cd frontend && npx tsc --noEmit && cd .. && make lint`
Expected: clean exit (no tsc errors, no ruff or eslint errors).

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/IngredientEditor.tsx
git commit -m "feat(IngredientEditor): inline kcal edit + details panel + my-food tag"
```

---

## Task 8: Manual smoke test

**Files:** none — manual verification only.

- [ ] **Step 1: Start the dev stack**

Run: `make dev`
Wait until both frontend (5173) and backend (8000) are up.

- [ ] **Step 2: Log in and create a meal with at least one ingredient**

Use the Telegram capture or chat input on the Today page to log: "100ml cow milk and 2 chapati".

- [ ] **Step 3: Verify the inline kcal edit**

In the pending meal review UI:
- Each ingredient row shows a number input for kcal.
- Type a different number into the kcal field and click outside (blur).
- The total kcal at the bottom of the meal updates.

- [ ] **Step 4: Verify the Edit panel**

- Click **Edit** next to one ingredient.
- The panel expands below the row showing protein/carbs/fat/fiber inputs and a "Save these values as my ..." checkbox.
- Edit a macro and click **Save** — the row reflects the edit, panel collapses.
- Re-open Edit, change a value, click **Cancel** — the value is unchanged.

- [ ] **Step 5: Verify save-as-my-food persistence**

- Open Edit on a row whose source is `llm`.
- Tick the "Save these values..." checkbox, click **Save**.
- The source label flips to **★ my food**.
- Confirm the meal.
- Log a new meal containing the same ingredient name. The new row's source should be **user** (not `llm` or `usda`), and kcal should match the value you saved.

- [ ] **Step 6: Verify the disabled state**

- On a row with no `grams_equivalent` (rare; can be reproduced by adding a brand-new "+ Add ingredient" row and not picking a unit that resolves grams), the save-as-my-food checkbox is disabled with a tooltip "Need a gram equivalent to save".

- [ ] **Step 7: Note any issues, then close dev stack**

If anything misbehaves, capture details and return to the relevant task. Otherwise stop the dev stack.

---

## Self-Review (already performed)

- **Spec coverage**: each spec section maps to a task — schema (Task 1), endpoint+tests (Tasks 2-3), API+types (Task 4), panel component (Task 5), editor integration tests (Task 6), editor implementation (Task 7), manual verification (Task 8).
- **Type consistency**: `DetailsPanelSaveArgs` is defined in Task 5 and consumed in Task 7. `UserCorrectionRequest` is defined in Task 1 (backend) and Task 4 (frontend type). `saveUserFoodCorrection` signature matches across Tasks 4, 6, 7.
- **No placeholders**: every step has either complete code or an exact command + expected output.
- **Risks acknowledged in spec**: stale `grams_equivalent` and name-normalization collisions documented; no automatic mitigation needed.
