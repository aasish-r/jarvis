# Phase 7: Guidelines Domain — Pattern Map

**Mapped:** 2026-05-22
**Files analyzed:** 14 (10 new, 3 modified, 1 implied test+migration set)
**Analogs found:** 14 / 14 (all surfaces have a direct in-repo analog)

---

## File Classification

| New/Modified File | Role | Data Flow | Closest Analog | Match Quality |
|-------------------|------|-----------|----------------|---------------|
| `backend/app/domains/guidelines/models.py` | model | CRUD | `backend/app/domains/goals/models.py` (`Goal` class) + JSON column from `backend/app/domains/events/models.py` (`GenericEvent.data`) | exact (composed) |
| `backend/app/domains/guidelines/schemas.py` | schema | request-response | `backend/app/domains/goals/schemas.py` | role-match (extends with discriminated union — no in-repo precedent for the union) |
| `backend/app/domains/guidelines/service.py` | service | CRUD | `backend/app/domains/goals/service.py` | exact |
| `backend/app/domains/guidelines/router.py` | router | request-response | `backend/app/domains/goals/router.py` | exact |
| `backend/app/main.py` (modified) | config | event-driven | `backend/app/main.py` lines 23 + 53 (existing `goals_router` registration) | exact |
| `backend/alembic/versions/<date>_add_guidelines_table.py` | migration | batch | `backend/alembic/versions/2026_05_20_wellbeing_v1_schema.py` (multi-table create_table with JSON column + indices) + `2026_05_21_add_users_timezone.py` (boolean defaults pattern) | exact |
| `frontend/src/api/guidelines.ts` | api-client | request-response | `frontend/src/api/goals.ts` | exact |
| `frontend/src/hooks/useGuidelines.ts` | hook | request-response | `frontend/src/hooks/useSettings.ts` (Query + Mutation + invalidation) — preferred over `useWeekTasks.ts` because Phase 7 D-14 mandates mutations live in the hook | exact |
| `frontend/src/pages/Guidelines.tsx` | page | request-response | `frontend/src/pages/Goals.tsx` | exact |
| `frontend/src/components/GuidelineModal.tsx` | component | request-response | `frontend/src/components/QuickAddModal.tsx` (full modal shell + `CyclePill` + `SelectPill`) | exact |
| `frontend/src/components/GuidelineCard.tsx` | component | request-response | `frontend/src/components/GoalCard.tsx` (card with overflow + click-to-edit) — read indirectly via `Goals.tsx` usage; `QuickAddModal.tsx` `pillIdle/pillActive` for the soft/hard pill | role-match |
| `frontend/src/components/DowChipPicker.tsx` | component | request-response | (no direct analog) — `pillIdle/pillActive` from `QuickAddModal.tsx` lines 16-19 + `EFFORT_CATEGORIES` array pattern lines 7-14 | partial — see "No Analog Found" |
| `frontend/src/App.tsx` (modified) | route-config | event-driven | `frontend/src/App.tsx` line 50 (`<Route path="/goals" element={<Goals />} />`) | exact |
| `backend/tests/domains/test_guidelines.py` | test | CRUD | `backend/tests/domains/test_goal_status.py` | exact |
| `frontend/src/__tests__/Guidelines.test.tsx` | test | request-response | `frontend/src/__tests__/CreateGoalForm.test.tsx` | role-match |

---

## Pattern Assignments

### `backend/app/domains/guidelines/models.py` (model, CRUD)

**Analog:** `backend/app/domains/goals/models.py` (Goal class) + `backend/app/domains/events/models.py` for the JSON column import.

**Imports pattern** (`goals/models.py` lines 1-7) — copy exactly, add JSON:
```python
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, func
from sqlalchemy.dialects.sqlite import JSON  # NEW — copy from events/models.py line 5
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base
```

**Core model shape** (mirrors `goals/models.py` lines 10-28; fields per CONTEXT D-02):
```python
class Guideline(Base):
    __tablename__ = "guidelines"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    kind: Mapped[str] = mapped_column(String(50), nullable=False)  # 'time_budget' | 'rule' (no CHECK — D-02)
    is_hard: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    dow_mask: Mapped[str] = mapped_column(String(7), nullable=False, default="MTWTFSS")
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="active")
    params: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )
```

**Notes for planner:**
- UUID PK + `user_id` FK is the universal pattern (see `goals/models.py:13-14`).
- `created_at` / `updated_at` with `server_default=func.now()` and `onupdate=func.now()` — verbatim from `goals/models.py:25-28`.
- `kind` stored as `String(50)`, **no CHECK constraint** per CONTEXT D-02 (forward-compat with `frequency_budget`).

---

### `backend/app/domains/guidelines/schemas.py` (schema, request-response)

**Analog:** `backend/app/domains/goals/schemas.py` for the Create/Update/Response triplet shape.

**Imports + shape pattern** (`goals/schemas.py` lines 1-4):
```python
from datetime import datetime
from typing import Annotated, Literal, Union

from pydantic import BaseModel, Field, field_validator
```

**Create/Update/Response triplet shape** (mirrors `goals/schemas.py`):
- `GuidelineCreate(BaseModel)` — required `kind`, `params`, optional `is_hard`/`dow_mask`/`status` defaults.
- `GuidelineUpdate(BaseModel)` — every field `Optional` for partial PATCH (mirror `goals/schemas.py:17-26`; PATCH semantics use `model_dump(exclude_unset=True)` per `goals/router.py:75`).
- `GuidelineResponse(BaseModel)` — `model_config = {"from_attributes": True}` is **mandatory** per `goals/schemas.py:44`.

**Status Literal pattern** (copy from `goals/schemas.py` line 48 `GoalStatusUpdate.status: Literal[...]`):
```python
class GuidelineStatus(BaseModel):
    status: Literal["active", "archived"]  # D-09
```

**Discriminated union for `params`** (NEW pattern — no in-repo precedent; CONTEXT D-01/D-03/D-04):
```python
class TimeBudgetParams(BaseModel):
    kind: Literal["time_budget"] = "time_budget"
    category: Literal["deep_work", "errand", "admin", "creative", "social", "exercise"]  # D-06
    target_minutes: int = Field(gt=0)
    period: Literal["daily", "weekly"]

class RuleParams(BaseModel):
    kind: Literal["rule"] = "rule"
    type: Literal["no_meetings_before", "no_meetings_after", "protect_block"]
    start_time: str | None = None  # 'HH:MM'
    end_time: str | None = None

    @field_validator("end_time", mode="after")
    @classmethod
    def _check_per_type_required(cls, v, info):
        # D-04: type-specific field requirements; planner: see CONTEXT D-04 for full rules.
        ...

GuidelineParams = Annotated[
    Union[TimeBudgetParams, RuleParams],
    Field(discriminator="kind"),
]
```

**Effort category vocabulary alignment** (CONTEXT D-06): copy the literal list exactly from `frontend/src/components/QuickAddModal.tsx` lines 7-14 and `backend/app/ai/task_parser.py:22`. Do NOT introduce a new enum.

---

### `backend/app/domains/guidelines/service.py` (service, CRUD)

**Analog:** `backend/app/domains/goals/service.py` — line-for-line copy of the CRUD shape.

**Imports + logger** (`goals/service.py` lines 1-9):
```python
import logging
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.guidelines.models import Guideline

logger = logging.getLogger(__name__)
```

**CRUD function signatures** (mirror `goals/service.py:12, 19, 24, 32, 55`):
```python
async def list_guidelines(
    db: AsyncSession, user_id: str, status: str | None = None
) -> list[Guideline]:
    stmt = select(Guideline).where(Guideline.user_id == user_id)
    if status:
        stmt = stmt.where(Guideline.status == status)
    result = await db.execute(stmt)
    items = list(result.scalars().all())
    logger.debug("Listed guidelines user=%s status=%s count=%d", user_id, status, len(items))
    return items

async def get_guideline(db: AsyncSession, user_id: str, guideline_id: str) -> Guideline | None:
    # mirror goals/service.py:19-21
    ...

async def create_guideline(db: AsyncSession, user_id: str, data: dict) -> Guideline:
    # mirror goals/service.py:24-29 — db.add + flush + logger.info
    ...

async def update_guideline(db: AsyncSession, guideline: Guideline, data: dict) -> Guideline:
    # mirror goals/service.py:32-40 — setattr loop + flush + refresh + logger.info
    ...

async def archive_guideline(db: AsyncSession, guideline: Guideline) -> Guideline:
    # NOT a hard delete (D-09). Set status='archived' + flush + refresh.
    guideline.status = "archived"
    await db.flush()
    await db.refresh(guideline)
    logger.info("Guideline archived id=%s user=%s", guideline.id, guideline.user_id)
    return guideline
```

**Calling-convention rule (LOCKED, CONTEXT D-16):** first arg `db: AsyncSession`, second `user_id: str` (or the entity itself for update/archive — see `goals/service.py:32` precedent: `update_goal(db, goal, data)`).

**Logging pattern** (`goals/service.py:15, 28, 39, 51, 56`): always `logger.info("Guideline {verb} id=%s user=%s", ...)`.

---

### `backend/app/domains/guidelines/router.py` (router, request-response)

**Analog:** `backend/app/domains/goals/router.py` lines 1-90 — thin router pattern, line-for-line.

**Imports + APIRouter declaration** (`goals/router.py` lines 1-29):
```python
import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.guidelines.schemas import (
    GuidelineCreate,
    GuidelineResponse,
    GuidelineUpdate,
)
from app.domains.guidelines.service import (
    archive_guideline,
    create_guideline,
    get_guideline,
    list_guidelines,
    update_guideline,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/guidelines", tags=["guidelines"])
```

**Endpoint shapes** (each one mirrors a `goals/router.py` route exactly):

| Endpoint | Mirrors | Notes |
|----------|---------|-------|
| `GET /api/guidelines` | `goals/router.py:32-38` (`list_goals_route`) | Optional `?status=active` query string per D-09 (default returns active+archived; planner / consumer filters). |
| `POST /api/guidelines` | `goals/router.py:41-48` (`create_goal_route`) | Pass `req.model_dump(exclude_none=True)` to service. |
| `GET /api/guidelines/{id}` | `goals/router.py:51-61` (`get_goal_route`) | 404 via `HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Guideline not found")`. |
| `PATCH /api/guidelines/{id}` | `goals/router.py:64-76` (`update_goal_route`) | Use `req.model_dump(exclude_unset=True)` so PATCH covers `is_hard` toggle, dow_mask edit, params edit (D-15). |
| `DELETE /api/guidelines/{id}` | `goals/router.py:79-90` (`delete_goal_route`) | **DIVERGE:** call `archive_guideline(db, g)` (NOT `delete_guideline`) per D-09. Return `{"ok": True}`. |

**Thin-router invariant** (CONTEXT D-16): each route does only `validate → fetch → call service → return Response.model_validate(...)`. No business logic in the router.

---

### `backend/app/main.py` (modified — register router)

**Analog:** the existing `goals_router` registration at lines 23 + 53.

**Add an import** (mirroring `main.py:23`):
```python
from app.domains.guidelines.router import router as guidelines_router
```

**Add `app.include_router` call** (mirroring `main.py:53`, alphabetical placement after `goals_router`):
```python
app.include_router(guidelines_router)
```

No other changes to `main.py`.

---

### `backend/alembic/versions/<date>_add_guidelines_table.py` (migration, batch)

**Analog:** `backend/alembic/versions/2026_05_20_wellbeing_v1_schema.py` lines 1-49 (single-table create_table with JSON column + indices) + `2026_05_21_add_users_timezone.py` for the simple file shape.

**Header pattern** (verbatim from `tz_users_2605` migration, lines 1-22):
```python
"""add guidelines table — Phase 7

Revision ID: guidelines_2607
Revises: tz_users_2605
Create Date: 2026-05-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "guidelines_2607"
down_revision: str | Sequence[str] | None = "tz_users_2605"  # confirm latest head before commit
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None
```

**`upgrade()` create_table pattern** (mirror `wellbeing_v1` lines 27-49 — `sa.Column` ordering; `ForeignKeyConstraint(["user_id"], ["users.id"])`; `PrimaryKeyConstraint("id")`):
```python
def upgrade() -> None:
    op.create_table(
        "guidelines",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("kind", sa.String(length=50), nullable=False),
        sa.Column("is_hard", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("dow_mask", sa.String(length=7), nullable=False, server_default="MTWTFSS"),
        sa.Column("status", sa.String(length=50), nullable=False, server_default="active"),
        sa.Column("params", sa.JSON(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_guidelines_user_id"),
        "guidelines",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        "ix_guidelines_user_status",
        "guidelines",
        ["user_id", "status"],
        unique=False,
    )
```

**`downgrade()`** (mirror `wellbeing_v1` lines 173-213 ordering: drop indices first, then table):
```python
def downgrade() -> None:
    op.drop_index("ix_guidelines_user_status", table_name="guidelines")
    op.drop_index(op.f("ix_guidelines_user_id"), table_name="guidelines")
    op.drop_table("guidelines")
```

**Boolean default note:** SQLite stores booleans as 0/1, so use `server_default=sa.text("0")` for `is_hard` (NOT `server_default="False"`). The `add_users_timezone` migration shows the string-default pattern for non-boolean cols.

---

### `frontend/src/api/guidelines.ts` (api-client, request-response)

**Analog:** `frontend/src/api/goals.ts` — copy verbatim, swap entity.

**Full file template** (mirror `api/goals.ts` lines 1-30):
```typescript
import type { Guideline, GuidelineCreate } from "../types/api";
import api from "./client";

export async function listGuidelines(): Promise<Guideline[]> {
  const res = await api.get<Guideline[]>("/guidelines");
  return res.data;
}

export async function createGuideline(data: GuidelineCreate): Promise<Guideline> {
  const res = await api.post<Guideline>("/guidelines", data);
  return res.data;
}

export async function updateGuideline(
  id: string,
  data: Partial<GuidelineCreate> & { is_hard?: boolean; dow_mask?: string; status?: "active" | "archived" },
): Promise<Guideline> {
  const res = await api.patch<Guideline>(`/guidelines/${id}`, data);
  return res.data;
}

export async function archiveGuideline(id: string): Promise<void> {
  await api.delete(`/guidelines/${id}`);  // backend translates DELETE → archive (D-09)
}
```

**Conventions enforced** (from `api/goals.ts`): named exports only, default-exported `api` instance imported as `import api from "./client"`, all paths relative to `/api` (the `client.ts` interceptor prefixes the base).

**Type definition placement:** add `Guideline`, `GuidelineCreate`, `GuidelinePatch` to `frontend/src/types/api.ts` (existing convention — see `api.ts:53` for `Goal`).

---

### `frontend/src/hooks/useGuidelines.ts` (hook, request-response)

**Analog:** `frontend/src/hooks/useSettings.ts` (Query + Mutation + invalidation) — preferred over `useWeekTasks.ts` (read-only) because Phase 7 D-14 explicitly mandates mutation invalidation.

**Full file template** (mirror `useSettings.ts` lines 1-21, expanded for 4 mutations):
```typescript
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  archiveGuideline,
  createGuideline,
  listGuidelines,
  updateGuideline,
} from "../api/guidelines";
import type { Guideline, GuidelineCreate } from "../types/api";

export function useGuidelines() {
  const queryClient = useQueryClient();

  const { data: guidelines = [], isLoading: loading, isError, refetch } = useQuery({
    queryKey: ["guidelines"],
    queryFn: listGuidelines,
  });

  const invalidate = () =>
    queryClient.invalidateQueries({ queryKey: ["guidelines"] });

  const create = useMutation({
    mutationFn: (data: GuidelineCreate) => createGuideline(data),
    onSuccess: invalidate,
  });

  const update = useMutation({
    mutationFn: ({ id, patch }: { id: string; patch: Partial<GuidelineCreate> & { is_hard?: boolean; dow_mask?: string } }) =>
      updateGuideline(id, patch),
    onMutate: async ({ id, patch }) => {
      // Optimistic toggle for is_hard / dow_mask (D-08)
      await queryClient.cancelQueries({ queryKey: ["guidelines"] });
      const prev = queryClient.getQueryData<Guideline[]>(["guidelines"]);
      queryClient.setQueryData<Guideline[]>(["guidelines"], (old) =>
        (old ?? []).map((g) => (g.id === id ? { ...g, ...patch } : g)),
      );
      return { prev };
    },
    onError: (_err, _vars, ctx) => {
      if (ctx?.prev) queryClient.setQueryData(["guidelines"], ctx.prev);
    },
    onSettled: invalidate,
  });

  const archive = useMutation({
    mutationFn: (id: string) => archiveGuideline(id),
    onMutate: async (id) => {
      await queryClient.cancelQueries({ queryKey: ["guidelines"] });
      const prev = queryClient.getQueryData<Guideline[]>(["guidelines"]);
      queryClient.setQueryData<Guideline[]>(["guidelines"], (old) =>
        (old ?? []).filter((g) => g.id !== id),
      );
      return { prev };
    },
    onError: (_err, _vars, ctx) => {
      if (ctx?.prev) queryClient.setQueryData(["guidelines"], ctx.prev);
    },
    onSettled: invalidate,
  });

  return {
    guidelines,
    loading,
    isError,
    refetch,
    create: create.mutateAsync,
    update: update.mutateAsync,
    archive: archive.mutateAsync,
  };
}
```

**Query-key convention** (`useSettings.ts:9`): plain string array `["guidelines"]` — no user-scoping in the key (JWT scopes server-side per CONTEXT `<code_context>` "React Query keys"). Default 30s staleTime applies via `queryClient` global config.

---

### `frontend/src/pages/Guidelines.tsx` (page, request-response)

**Analog:** `frontend/src/pages/Goals.tsx` — page shell, header, list, empty state. UI-SPEC OVERRIDES the CONTEXT D-10 stacked-sections layout in favor of single combined list + filter row (validated sketch Variant C — see UI-SPEC §"Note on filter row vs CONTEXT D-10").

**Page wrapper + header** (verbatim from `Goals.tsx` lines 42-55, swap copy):
```typescript
return (
  <div className="max-w-[640px] mx-auto">
    <div className="flex items-center justify-between mb-8">
      <h1 className="font-serif text-[22px] font-normal text-text-primary leading-[1.2] tracking-tight">
        Guidelines
      </h1>
      <button
        onClick={() => setKindPicker(true)}
        className="text-xs text-accent-gold hover:underline"
      >
        + New guideline
      </button>
    </div>
    {/* ... filter pill row, list, empty state ... */}
  </div>
);
```

**Loading + empty-state pattern** (from `Goals.tsx:66-72`):
```typescript
{loading && <p className="text-sm italic text-text-dim">Loading…</p>}

{!loading && guidelines.length === 0 && filter === "all" && (
  <EmptyStateCard onAddBudget={...} onAddRule={...} />  // UI-SPEC empty-state copy
)}
```

**State migration:** Goals.tsx uses local `useState` + manual `refresh()` (Phase 6 flagged this as debt). Guidelines.tsx replaces it with `const { guidelines, loading, create, update, archive } = useGuidelines();` per D-14.

**List rendering** (mirror `Goals.tsx:74-101`): replace `activeGoals.map` with filtered `guidelines.filter(matchesFilter)` + `<GuidelineCard guideline={...} onEdit={...} onTogglePill={...} onArchive={...} />`.

**No `inactiveGoals` re-activate strip** — archived guidelines are not exposed in v1 per CONTEXT D-09.

---

### `frontend/src/components/GuidelineModal.tsx` (component, request-response)

**Analog:** `frontend/src/components/QuickAddModal.tsx` — full modal shell, `CyclePill` (lines 21-43), `SelectPill` (lines 45-101), backdrop + escape behavior.

**Modal backdrop + frame** (verbatim shell from `QuickAddModal.tsx` lines 222-239 — adjust copy and width per UI-SPEC `width: min(640px, 92vw)`):
```typescript
return (
  <div
    className="fixed inset-0 bg-black/35 flex items-center justify-center z-50"  // UI-SPEC backdrop rgba(45,42,38,0.35)
    onClick={onClose}
  >
    <div
      className="bg-bg-card border border-border-default rounded-lg shadow-lg"
      style={{ width: "min(640px, 92vw)" }}  // UI-SPEC modal width
      onClick={(e) => e.stopPropagation()}
    >
      <div className="flex justify-between items-center p-6 border-b border-border-subtle">
        <h2 className="font-serif text-[18px] font-normal">{title}</h2>
        <button onClick={onClose} className="text-text-dim hover:text-text-primary text-lg">
          ×
        </button>
      </div>
      {/* split form: 200px field-list + form */}
    </div>
  </div>
);
```

**Escape-to-close hook** (verbatim `QuickAddModal.tsx` lines 177-183):
```typescript
useEffect(() => {
  function handleKey(e: KeyboardEvent) {
    if (e.key === "Escape") onClose();
  }
  document.addEventListener("keydown", handleKey);
  return () => document.removeEventListener("keydown", handleKey);
}, [onClose]);
```

**Reused primitives:** import / extract `CyclePill` and `SelectPill` from `QuickAddModal.tsx` lines 21-101. UI-SPEC says "Could back rule-type tabs / period tabs (executor's choice)". The pill class tokens are in `QuickAddModal.tsx:16-19`:
```typescript
const pillBase = "px-2 py-0.5 rounded-lg text-[10px] cursor-pointer select-none transition-colors";
const pillIdle = `${pillBase} bg-bg-chip text-text-muted hover:bg-border-subtle`;
const pillActive = `${pillBase} bg-accent-gold-pale text-text-primary ring-1 ring-accent-gold`;
```
**Recommendation:** lift these primitives into `frontend/src/components/Pills.tsx` (or similar) so QuickAddModal and GuidelineModal share them rather than copy-paste. (Discretionary; NOT a CONTEXT decision.)

**Effort-category dropdown:** copy the `EFFORT_CATEGORIES` constant verbatim from `QuickAddModal.tsx` lines 7-14 — this is the canonical vocabulary per CONTEXT D-06.

**Kind-locked behavior** (CONTEXT D-11): pass `kind` as a prop; render the non-current kind tab as `disabled`. Do not rely on internal state for kind selection inside the modal.

---

### `frontend/src/components/GuidelineCard.tsx` (component, request-response)

**Analog:** `frontend/src/components/GoalCard.tsx` (card layout + overflow + click-to-edit). Reuse `pillIdle`/`pillActive` from `QuickAddModal.tsx` for the soft/hard pill.

**Card frame + hover** (mirror UI-SPEC §"Card frame" + Goals.tsx existing tokens):
```typescript
<div
  className={`bg-bg-card border border-border-default rounded-md p-4 cursor-pointer hover:border-accent-gold-soft transition-colors ${isHard ? "border-l-[3px] border-l-accent-red" : ""}`}
  onClick={onEdit}
>
  {/* title block + right cluster (dow + pill + overflow) */}
</div>
```

**Soft/hard pill** (UI-SPEC §"Hard pill semantics" — `<button>` with `aria-pressed`):
```typescript
<button
  type="button"
  aria-pressed={guideline.is_hard}
  onClick={(e) => {
    e.stopPropagation();  // don't open the edit modal
    onTogglePill();       // optimistic PATCH via useGuidelines.update
  }}
  title={guideline.is_hard ? "Soften to warning…" : "Make this a hard rule…"}
  className={`h-[22px] px-2 rounded-full text-[11px] tracking-[0.02em] ${
    guideline.is_hard
      ? "bg-[rgba(194,90,62,0.10)] text-accent-red border border-accent-red"
      : "bg-bg-chip text-text-muted hover:bg-[rgba(194,90,62,0.10)]"
  }`}
>
  {guideline.is_hard ? "hard" : "soft"}
</button>
```

**Overflow `⋯` menu** (mirror `SelectPill` open-state pattern from `QuickAddModal.tsx:45-101` — `useRef` + outside-click close).

---

### `frontend/src/components/DowChipPicker.tsx` (component, request-response)

**No direct analog.** Closest reusable bits:
- Pill class tokens from `QuickAddModal.tsx:16-19` (use `pillActive` for selected days, `pillIdle` for unselected).
- `EFFORT_CATEGORIES`-style readonly tuple pattern from `QuickAddModal.tsx:7-14` for the day list.

**Skeleton template** (DOW_INDEX is `"MTWTFSS"`):
```typescript
const DOW_INDEX = ["M", "T", "W", "T", "F", "S", "S"] as const;
const SHORTCUTS = {
  "Every day": "MTWTFSS",
  "Weekdays": "MTWTF--",
  "Weekends": "-----SS",
} as const;

export function DowChipPicker({
  mask,
  onChange,
}: { mask: string; onChange: (m: string) => void }) {
  function toggle(idx: number) {
    const chars = mask.split("");
    chars[idx] = chars[idx] === "-" ? DOW_INDEX[idx] : "-";
    onChange(chars.join(""));
  }
  return (
    <div>
      <div className="flex gap-1 mb-2">
        {Object.entries(SHORTCUTS).map(([label, m]) => (
          <button key={label} onClick={() => onChange(m)} className="text-[12px] text-text-muted hover:text-accent-gold">
            {label}
          </button>
        ))}
      </div>
      <div className="flex gap-1">
        {DOW_INDEX.map((letter, idx) => {
          const on = mask[idx] !== "-";
          return (
            <button
              key={idx}
              onClick={() => toggle(idx)}
              className={`w-8 h-8 rounded-full text-[11px] ${on ? "bg-accent-gold text-text-oncard-dark" : "bg-bg-chip text-text-dim"}`}
            >
              {letter}
            </button>
          );
        })}
      </div>
    </div>
  );
}
```

UI-SPEC §"dow input" mandates **32px** touch targets in the modal but **16px** read-only chips on the card — render two variants (or pass a size prop).

---

### `frontend/src/App.tsx` (modified — add route)

**Analog:** the existing `/goals` route at `App.tsx:50`.

**Add an import** (after `import { Goals } from "./pages/Goals";` line 8):
```typescript
import { Guidelines } from "./pages/Guidelines";
```

**Add a `<Route>`** (alphabetical, between `/goals` and `/journal`):
```typescript
<Route path="/guidelines" element={<Guidelines />} />
```

No other changes to `App.tsx`. Nav link addition (if any) lives in `frontend/src/layouts/AppLayout.tsx` per `frontend/CLAUDE.md` "Adding a New Page" recipe — confirm with planner whether Phase 7 includes nav surfacing or defers to Phase 10.

---

### `backend/tests/domains/test_guidelines.py` (test, CRUD)

**Analog:** `backend/tests/domains/test_goal_status.py` — pytest-asyncio fixture + `client` http fixture pattern.

**Auth fixture pattern** (verbatim `test_goal_status.py:4-10`):
```python
import pytest

@pytest.fixture
async def auth_and_user(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "guideline@example.com", "password": "secret123", "name": "Test"},  # pragma: allowlist secret
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}, res.json()["user"]["id"]
```

**Test shape pattern** (mirror `test_goal_status.py:13-25`):
```python
async def test_create_time_budget(client, auth_and_user):
    headers, _ = auth_and_user
    res = await client.post(
        "/api/guidelines",
        headers=headers,
        json={
            "kind": "time_budget",
            "params": {"kind": "time_budget", "category": "deep_work",
                       "target_minutes": 240, "period": "daily"},
            "dow_mask": "MTWTF--",
        },
    )
    assert res.status_code == 200
    assert res.json()["kind"] == "time_budget"
    assert res.json()["is_hard"] is False  # D-07 default soft
```

**Coverage targets** (one test per CONTEXT decision):
- `test_create_time_budget` (D-03)
- `test_create_rule_no_meetings_before_requires_end_time` (D-04 validator)
- `test_create_rule_protect_block_requires_both_times` (D-04)
- `test_invalid_category_rejected` (D-06 — Literal enforcement; expect 422)
- `test_dow_mask_default_is_every_day` (D-05)
- `test_patch_is_hard_toggle` (D-08)
- `test_delete_archives_not_hard_deletes` (D-09 — DELETE returns 200; subsequent `list` with `?status=active` excludes it)
- `test_user_scoping` (cross-user 404 — universal pattern; mirror `test_goals.py`)

**Status code rule:** Pydantic Literal violations return `422` per `test_goal_status.py:67`.

---

### `frontend/src/__tests__/Guidelines.test.tsx` (test, request-response)

**Analog:** `frontend/src/__tests__/CreateGoalForm.test.tsx` — pure form/component tests with `vi.fn()` mocks. For full-page tests with React Query, mirror `App.test.tsx`.

**Imports + render shape** (verbatim `CreateGoalForm.test.tsx:1-4`):
```typescript
import { render, screen, fireEvent } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { GuidelineModal } from "../components/GuidelineModal";
```

**Coverage targets** (per UI-SPEC State Inventory):
- empty state renders empty CTA copy
- click `+ New guideline` opens kind picker
- soft/hard pill click triggers mutation (mock the hook)
- archive prompts `window.confirm` (`window.confirm = vi.fn(() => true)` setup pattern — search the repo for the existing precedent)
- modal Escape closes (mirror `CreateGoalForm.test.tsx:44-51`)
- validation: empty target shows inline error
- validation: protect_block end ≤ start shows inline error

---

## Shared Patterns

### Authentication (backend)

**Source:** `backend/app/core/auth/dependencies.py` (referenced via `get_current_user`).
**Apply to:** every router endpoint in `guidelines/router.py`.
**Pattern (verbatim from `goals/router.py:34-35`):**
```python
current_user: User = Depends(get_current_user),
db: AsyncSession = Depends(get_db),
```

Every guideline endpoint MUST take both. `current_user.id` is then passed as `user_id` to service calls.

### User-scoped queries (backend)

**Source:** `backend/app/domains/goals/service.py:13`.
**Apply to:** every query in `guidelines/service.py`.
**Pattern:**
```python
select(Guideline).where(Guideline.user_id == user_id)
```

There is no admin / cross-user surface. CONTEXT `<code_context>` and root `CLAUDE.md` both restate this rule.

### Logging (backend)

**Source:** `backend/app/domains/goals/service.py:9`.
**Apply to:** every service module + router module.
**Pattern:**
```python
logger = logging.getLogger(__name__)
# ...
logger.info("Guideline created id=%s user=%s", g.id, user_id)  # mutations at INFO
logger.debug("Listed guidelines user=%s count=%d", user_id, len(items))  # reads at DEBUG
```

### 404 error handling (backend)

**Source:** `backend/app/domains/goals/router.py:58-60`.
**Apply to:** every `get_*` / `update_*` / `delete_*` route.
**Pattern:**
```python
g = await get_guideline(db, current_user.id, guideline_id)
if not g:
    logger.info("Guideline not found id=%s user=%s", guideline_id, current_user.id)
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Guideline not found")
```

### Frontend API client (frontend)

**Source:** `frontend/src/api/client.ts` (default-exported axios instance with JWT interceptor).
**Apply to:** `frontend/src/api/guidelines.ts`.
**Pattern (from `api/goals.ts:2`):**
```typescript
import api from "./client";
// then: api.get / api.post / api.patch / api.delete with paths like "/guidelines/..."
```

### Tailwind tokens (frontend)

**Source:** `frontend/src/index.css` `@theme` block.
**Apply to:** every new component.
**Locked tokens (per CONTEXT `<code_context>` + UI-SPEC §Color):**
- Backgrounds: `bg-bg-page`, `bg-bg-card`, `bg-bg-chip`, `bg-bg-edit`
- Borders: `border-border-default`, `border-border-subtle`
- Text: `text-text-primary`, `text-text-secondary`, `text-text-muted`, `text-text-dim`, `text-text-oncard-dark`
- Accents: `accent-gold` (gold), `accent-gold-soft` (hover), `accent-gold-pale` (pill active bg), `accent-red` (hard / destructive)

`frontend/CLAUDE.md` reaffirms: "Tailwind for all styling — no CSS files, no inline styles."

### React Query setup (frontend)

**Source:** `frontend/src/lib/queryClient.ts`.
**Apply to:** `useGuidelines.ts`.
**Pattern:** No custom configuration — global `staleTime: 30s`, `retry: 1` apply automatically. Use `["guidelines"]` as the query key (no user scoping). Mutations call `queryClient.invalidateQueries({ queryKey: ["guidelines"] })` (mirror `useSettings.ts:13-18`, expanded with optimistic updates per CONTEXT D-08).

### Effort-category vocabulary (cross-stack alignment)

**Source (canonical):** `backend/app/ai/task_parser.py:22` — `["deep_work", "errand", "admin", "creative", "social", "exercise"]`.
**Mirror (frontend):** `frontend/src/components/QuickAddModal.tsx:7-14` (same constant).
**Apply to:**
- `backend/app/domains/guidelines/schemas.py` `TimeBudgetParams.category: Literal[...]`
- `frontend/src/components/GuidelineModal.tsx` category dropdown options.

CONTEXT D-06 LOCKS this alignment. Do NOT introduce a parallel "focus / personal / exercise" enum.

---

## No Analog Found

| File | Role | Data Flow | Reason |
|------|------|-----------|--------|
| `backend/app/domains/guidelines/schemas.py` (discriminated union for `params`) | schema | request-response | No existing Pydantic discriminated-union pattern in the repo. `events/models.py` uses generic `JSON dict` with no API-side discrimination. **Planner: this is a NEW pattern Phase 7 introduces — establish the convention here for future kinds (`frequency_budget`).** Document the pattern at the top of `schemas.py`. |
| `frontend/src/components/DowChipPicker.tsx` | component | request-response | No prior 7-slot toggle component. Closest building blocks are `pillIdle`/`pillActive` and the readonly tuple pattern from `QuickAddModal.tsx`. **Planner: build new; consider whether to share between modal (32px touch targets) and card (16px display)** — UI-SPEC explicitly requires both sizes. |
| Empty-state CTA card on `Guidelines.tsx` | component | request-response | `Goals.tsx:69-71` only has a one-line italic placeholder. UI-SPEC mandates a richer dashed `bg-bg-edit` card with two CTAs. **Planner: build new from UI-SPEC `references/page-layout.md` §Empty state CTA card; no in-repo analog.** |
| Filter pill row | component | request-response | No filter-row in `Goals.tsx` or `Tasks.tsx`. UI-SPEC validates Variant C single-list-with-filter (overrides CONTEXT D-10). **Planner: build new; pill cluster sits in `bg-bg-chip rounded-pill` container per UI-SPEC.** |

---

## Metadata

**Analog search scope:**
- `backend/app/domains/{goals,tasks,events,wellbeing,settings}/` — domain-pattern reference
- `backend/alembic/versions/` (most recent 5) — migration shape
- `backend/tests/domains/test_goal*.py` — test fixture + auth pattern
- `frontend/src/{pages,components,hooks,api,types}/` — UI surface analogs
- `frontend/src/__tests__/{CreateGoalForm,App}.test.tsx` — test pattern

**Files scanned:** ~30 (CONTEXT.md `<canonical_refs>` already enumerated the strong matches; cross-checked each).

**Pattern extraction date:** 2026-05-22

**Cross-references for planner:**
- All CONTEXT decisions D-01 through D-18 are reflected in pattern assignments above (every `mirror`/`copy` annotation cites both the analog file:line AND the locking decision).
- UI-SPEC OVERRIDES CONTEXT D-10 (single-list filter row replaces stacked sections — see UI-SPEC §"Note on filter row vs CONTEXT D-10"). Pattern assignments for `Guidelines.tsx` and the filter-row component reflect the SPEC, not D-10.
- Phase 11 / Phase 10 consumer contracts (`<code_context>` §"Integration Points"): `list_guidelines(db, user_id, status='active')` is the stable read API — keep the signature LOCKED.
