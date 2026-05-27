# Phase 11: AI Day Planner + Validator + Proposal UI - Pattern Map

**Mapped:** 2026-05-26
**Files analyzed:** 10 new/modified files
**Analogs found:** 10 / 10

## File Classification

| New/Modified File | Role | Data Flow | Closest Analog | Match Quality |
|-------------------|------|-----------|----------------|---------------|
| `backend/app/ai/day_planner.py` | service | request-response | `backend/app/ai/week_planner.py` | exact |
| `backend/app/ai/schemas.py` (extend) | model | transform | `backend/app/ai/schemas.py` | exact |
| `backend/app/domains/planner/validator.py` | utility | transform | `backend/app/domains/planner/compute_day.py` | role-match |
| `backend/app/domains/planner/router.py` (extend) | controller | request-response | `backend/app/domains/planner/router.py` | exact |
| `frontend/src/api/planner.ts` (extend) | service | request-response | `frontend/src/api/planner.ts` | exact |
| `frontend/src/types/api.ts` (extend) | model | N/A | `frontend/src/types/api.ts` | exact |
| `frontend/src/hooks/useAiPlan.ts` | hook | request-response | `frontend/src/hooks/usePlannerSlots.ts` | exact |
| `frontend/src/pages/Planner.tsx` (extend) | component | event-driven | `frontend/src/pages/Planner.tsx` | exact |
| `frontend/src/components/ReasoningRail.tsx` (extend) | component | event-driven | `frontend/src/components/ReasoningRail.tsx` | exact |
| `frontend/src/stores/proposalStore.ts` | store | event-driven | `frontend/src/stores/plannerPageStore.ts` | role-match |

## Pattern Assignments

### `backend/app/ai/day_planner.py` (service, request-response)

**Analog:** `backend/app/ai/week_planner.py`

**Imports pattern** (lines 1-5):
```python
import json
import logging

from app.ai.llm import LiteLLMClient
from app.domains.tasks.schemas import InsightResponse
```

**Class + method structure** (lines 39-90):
```python
class WeekPlanner:
    def __init__(self, llm: LiteLLMClient):
        self.llm = llm

    async def plan(
        self,
        backlog_tasks: list[dict],
        already_scheduled: list[dict],
        week_start: str,
        insights: list[InsightResponse],
        calendar_events: list[dict] | None = None,
    ) -> dict:
        if not backlog_tasks:
            return {"week_summary": "No backlog tasks to schedule.", "arrangements": []}

        backlog_block = json.dumps(backlog_tasks, indent=2)
        # ... format context sections ...

        user_msg = (
            f"Week starting: {week_start}\n\n"
            f"Calendar blocks this week:\n{calendar_block}\n\n"
            # ... build prompt from formatted sections ...
        )

        logger.info("Week plan starting backlog=%d insights=%d", len(backlog_tasks), len(insights))
        from app.ai.schemas import WeekPlanResult

        result = await self.llm.complete(
            user_msg, response_model=WeekPlanResult, system_prompt=PLAN_SYSTEM
        )
        logger.info(
            "Week plan complete arrangements=%d summary_len=%d",
            len(result.arrangements),
            len(result.week_summary),
        )
        return {
            "week_summary": result.week_summary,
            "arrangements": [a.model_dump() for a in result.arrangements],
        }
```

**System prompt constant pattern** (lines 9-24):
```python
PLAN_SYSTEM = (
    "You are Jarvis, a personal life coach AI. "
    "Distribute the user's backlog tasks across the coming week.\n\n"
    "Scheduling heuristics:\n"
    "- Due-date tasks MUST be scheduled before their deadline\n"
    # ... multi-line string with constraints and JSON schema description ...
    'Return JSON: {week_summary: "one paragraph explaining your approach", '
    "arrangements: [{task_id, suggested_date (YYYY-MM-DD), "
    "suggested_time (HH:MM or null), reasoning}]}\n"
    "Only include tasks you are scheduling. Skip tasks that are better left in the backlog."
)
```

**Key architectural note:** Day planner follows same pattern but must:
1. Accept `DayPlan` output from `compute_day()` as primary input
2. Include cross-domain context (sleep, guidelines with weekly pace, feedback)
3. Return `ProposedDayPlan` Pydantic model (new schema)
4. Support retry on validator failure (up to 2x, passing violation details back to LLM)

---

### `backend/app/ai/schemas.py` (extend with ProposedDayPlan model)

**Analog:** `backend/app/ai/schemas.py` lines 180-189

**Existing Pydantic response_model pattern:**
```python
class ArrangementItem(BaseModel):
    task_id: str
    suggested_date: str
    suggested_time: str | None = None
    reasoning: str


class WeekPlanResult(BaseModel):
    week_summary: str = ""
    arrangements: list[ArrangementItem] = []
```

**New models to add** (follow same flat style with typed fields and defaults):
- `ProposedBlock` — starts_at, ends_at, block_type, effort_category, task_ids, reasoning, is_existing_move (bool for D-13)
- `SkippedTask` — task_id, reasoning
- `ProposedDayPlan` — blocks: list[ProposedBlock], skipped_tasks: list[SkippedTask], plan_summary: str

---

### `backend/app/domains/planner/validator.py` (utility, transform)

**Analog:** `backend/app/domains/planner/compute_day.py` lines 137-166 and 257-423

**Pure function style** (evaluation functions):
```python
async def _evaluate_guidelines(
    db: AsyncSession,
    user_id: str,
    d: date,
    day_blocks: list[TimeBlock],
    gcal_events: list[dict],
    tz: ZoneInfo,
) -> list[GuidelineProgressOut]:
    """Evaluate all active guidelines for today (D-18 through D-24)."""
    guidelines = await list_guidelines(db, user_id, status="active")
    weekday_index = d.weekday()

    results: list[GuidelineProgressOut] = []
    for guideline in guidelines:
        dow_applies_today = _check_dow_mask(guideline.dow_mask, weekday_index)
        # ... dispatch to specific evaluator ...
        results.append(progress)
    return results
```

**Violation checking pattern** (lines 299-423):
```python
def _check_rule_violations(
    rule_type: str,
    rule_params: dict,
    gcal_events: list[dict],
    day_blocks: list[TimeBlock],
    tz: ZoneInfo,
) -> list[RuleViolation]:
    """Check for violations against both gcal events and time_blocks (D-23)."""
    violations: list[RuleViolation] = []

    if rule_type == "no_meetings_before":
        boundary_str = rule_params.get("end_time") or rule_params.get("start_time", "")
        # ... parse and check ...
        for event in gcal_events:
            if _is_all_day_event(event):
                continue
            event_start = _get_event_local_time(event, tz)
            if event_start is not None and event_start < boundary_time:
                violations.append(
                    RuleViolation(
                        gcal_event_id=event.get("id"),
                        summary=event.get("summary", "Untitled event"),
                        reason=(
                            f"Starts at {event_start.strftime('%H:%M')}"
                            f" which is before {boundary_str}"
                        ),
                    )
                )
    # ... more rule types ...
    return violations
```

**Key pattern:** Validator should follow the same approach:
1. Accept proposed blocks + gcal_events + guidelines (pre-fetched from compute_day)
2. Return a structured result with `is_valid: bool`, `hard_violations: list`, `soft_warnings: list`
3. Each violation has specific details (which block, which constraint, human-readable reason)
4. Pure function (or receives pre-fetched data) — no DB calls inside the validator itself

---

### `backend/app/domains/planner/router.py` (extend with 2 new endpoints)

**Analog:** `backend/app/domains/planner/router.py` lines 30-86

**Endpoint pattern** (lines 30-48):
```python
@router.get("/day", response_model=DayPlan)
async def get_day_plan(
    date: str | None = Query(default=None, description="YYYY-MM-DD format"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return the full DayPlan for the given date (or user's today if omitted)."""
    if date is not None:
        try:
            d = date_type.fromisoformat(date)
        except ValueError as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid date format. Use YYYY-MM-DD.",
            ) from e
    else:
        d = await today(db, current_user.id)

    return await compute_day(db, current_user.id, d)
```

**POST handler pattern** (lines 51-58):
```python
@router.post("/slots", response_model=TimeBlockOut)
async def create_slot_route(
    req: SlotCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    block = await create_slot(db, current_user.id, req.model_dump())
    return TimeBlockOut.model_validate(block)
```

**New endpoints follow same pattern:**
- `POST /api/planner/ai-plan` — accepts date in request body, calls day_planner, returns ProposedDayPlan or error
- `POST /api/planner/ai-plan/feedback` — accepts feedback payload, logs to ai_audit_logs

---

### `frontend/src/hooks/useAiPlan.ts` (hook, request-response)

**Analog:** `frontend/src/hooks/usePlannerSlots.ts` lines 1-149

**Mutation hook pattern with optimistic updates:**
```typescript
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { createSlot, deleteSlot, updateSlot } from "../api/planner";
import type { DayPlan, PlannerTimeBlock, SlotCreateRequest, SlotUpdateRequest } from "../types/api";

export function usePlannerSlots(date: string) {
  const queryClient = useQueryClient();
  const queryKey = ["dayPlan", date];

  const create = useMutation({
    mutationFn: (data: SlotCreateRequest) => createSlot(data),

    onMutate: async (data) => {
      await queryClient.cancelQueries({ queryKey });
      const prev = queryClient.getQueryData<DayPlan>(queryKey);
      // ... optimistic update ...
      return { prev };
    },

    onError: (_err, _vars, context) => {
      if (context?.prev) {
        queryClient.setQueryData(queryKey, context.prev);
      }
    },

    onSettled: () => {
      queryClient.invalidateQueries({ queryKey });
    },
  });

  return {
    createSlot: create.mutate,
    isCreating: create.isPending,
  };
}
```

**For useAiPlan:** Same useMutation pattern for the generate action, but:
- `mutationFn` calls `POST /api/planner/ai-plan`
- No optimistic update (shows loading state instead)
- On success: store proposal in localStorage + local state
- Expose `isPending`, `error`, `data` (the proposal)
- Separate mutation for accepting individual blocks (calls existing `createSlot`)
- Separate mutation for feedback (calls `POST /api/planner/ai-plan/feedback`)

---

### `frontend/src/api/planner.ts` (extend with AI plan endpoints)

**Analog:** `frontend/src/api/planner.ts` lines 1-31

**API function pattern:**
```typescript
import type { DayPlan, PlannerTimeBlock, SlotCreateRequest, SlotUpdateRequest } from "../types/api";
import api from "./client";

export async function fetchDayPlan(date: string): Promise<DayPlan> {
  const res = await api.get<DayPlan>("/planner/day", { params: { date } });
  return res.data;
}

export async function createSlot(data: SlotCreateRequest): Promise<PlannerTimeBlock> {
  const res = await api.post<PlannerTimeBlock>("/planner/slots", data);
  return res.data;
}
```

**New functions to add:**
- `generateAiPlan(date: string): Promise<ProposedDayPlan>`
- `submitAiPlanFeedback(data: AiPlanFeedback): Promise<void>`

---

### `frontend/src/stores/proposalStore.ts` (store, event-driven)

**Analog:** `frontend/src/stores/plannerPageStore.ts` lines 1-38

**useSyncExternalStore pattern:**
```typescript
import type { DragEndEvent } from "@dnd-kit/core";
import { useSyncExternalStore } from "react";

interface PlannerPageState {
  onDragEnd: ((e: DragEndEvent) => void) | null;
}

let state: PlannerPageState = {
  onDragEnd: null,
};
const listeners = new Set<() => void>();

function emit() {
  listeners.forEach((l) => l());
}

export const plannerPageStore = {
  register(handlers: Partial<PlannerPageState>) {
    state = { ...state, ...handlers };
    emit();
  },
  clear() {
    state = { onDragEnd: null };
    emit();
  },
  getSnapshot: () => state,
  subscribe: (listener: () => void) => {
    listeners.add(listener);
    return () => listeners.delete(listener);
  },
};

export function usePlannerPageStore() {
  return useSyncExternalStore(
    plannerPageStore.subscribe,
    plannerPageStore.getSnapshot,
  );
}
```

**For proposalStore:** Same external store pattern but:
- State holds `ProposedDayPlan | null`, loading, error
- Actions: `setProposal`, `acceptBlock(blockId)`, `rejectBlock(blockId)`, `approveAll`, `clear`
- Hydrate from localStorage on init (`jarvis_plan_proposal_{userId}_{date}`)
- Persist to localStorage on every state change
- Expose `useProposalStore()` hook

---

### `frontend/src/pages/Planner.tsx` (extend with proposal overlay)

**Analog:** Self — current file structure (lines 1-196)

**Layout structure to extend:**
```typescript
return (
  <div className="relative h-[calc(100vh-56px)]">
    <div className={`flex h-full ...`}>
      {/* Left: Task Rail */}
      <TaskRail ... />

      {/* Center: Time Grid */}
      <div className="flex-1 min-w-0 bg-bg-page flex flex-col">
        <PlannerHeader ... />
        {!loading && !error && (
          <TimeGrid
            scheduledBlocks={dayPlan?.scheduled_blocks ?? []}
            gcalEvents={dayPlan?.gcal_events ?? []}
            selectedDate={selectedDate}
            onDeleteBlock={deleteSlot}
            onResizeBlock={(id, newEndsAt) =>
              updateSlot({ id, data: { ends_at: newEndsAt } })
            }
          />
        )}
      </div>

      {/* Right: Reasoning Rail */}
      <ReasoningRail guidelines={dayPlan.guidelines} />
    </div>
  </div>
);
```

**Extension points:**
1. Pass `proposedBlocks` to `TimeGrid` for overlay rendering (dashed border + gold fill)
2. Pass `proposal` state + actions to `ReasoningRail` for reasoning list + "Plan my day" button
3. Add persistent error card (when AI generation fails after retries) between header and grid
4. Loading state during AI generation (disable "Plan my day" button)

---

### `frontend/src/components/ReasoningRail.tsx` (extend with Plan button + reasoning list)

**Analog:** Self — current file (lines 1-30)

**Current structure:**
```typescript
export function ReasoningRail({ guidelines }: Props) {
  return (
    <aside className="w-[260px] shrink-0 border-l border-border-subtle bg-bg-rail flex flex-col h-full">
      {/* Top section: AI reasoning placeholder */}
      <div className="flex-1 overflow-y-auto px-4 py-4">
        <div className="text-[10px] uppercase tracking-wider text-accent-gold mb-1">
          Jarvis
        </div>
        <p className="text-[11px] text-text-muted">
          Once you schedule tasks, Jarvis will explain why this plan makes sense.
        </p>
      </div>

      {/* Bottom section: Guidelines progress pinned at bottom */}
      <div className="mt-auto px-4 py-3 border-t border-border-subtle">
        ...
      </div>
    </aside>
  );
}
```

**Extension:** Replace the placeholder text in the top section with:
1. "Plan my day" button (prominent CTA) at top
2. When proposal is active: list of per-block reasoning items (scrollable)
3. "Approve All" button when proposal is pending
4. Highlighting interaction between grid blocks and reasoning entries

---

### `frontend/src/components/DraggableTaskChip.tsx` (reference for AI styling)

**Analog:** Self — demonstrates the gold accent pattern for AI suggestions (lines 48-54)

**AI suggestion styling pattern:**
```typescript
className={`bg-bg-card border rounded cursor-grab active:cursor-grabbing transition-colors ${
  isSuggestion
    ? "border-accent-gold-pale border-l-2 border-l-accent-gold"
    : isOverdue
      ? "border-border-default border-l-2 border-l-accent-red"
      : "border-border-default"
}`}
```

**For proposed blocks on the grid:** Extend this gold accent theme with:
- Dashed border (`border-dashed`)
- Translucent gold fill (`bg-accent-gold/10` or similar)
- Accept/reject mini-buttons overlaid on block

---

## Shared Patterns

### Authentication (Backend)
**Source:** `backend/app/domains/planner/router.py` lines 30-35
**Apply to:** Both new endpoints (`POST /api/planner/ai-plan`, `POST /api/planner/ai-plan/feedback`)
```python
from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User

@router.post("/ai-plan")
async def generate_ai_plan(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
```

### Audit Logging
**Source:** `backend/app/ai/audit.py` lines 10-29
**Apply to:** `day_planner.py` (log generation), router feedback endpoint (log accept/reject)
```python
async def log_llm_call(
    db: AsyncSession,
    user_id: str,
    action_type: str,
    input_summary: str,
    output_data: dict,
    model_used: str,
    source_id: str | None = None,
) -> None:
    log = AiAuditLog(
        user_id=user_id,
        source_id=source_id,
        action_type=action_type,
        input_summary=input_summary[:500],
        output_data=output_data,
        model_used=model_used,
    )
    db.add(log)
    await db.flush()
```

### LLM Client Call
**Source:** `backend/app/ai/llm.py` lines 29-66
**Apply to:** `day_planner.py`
```python
result = await self.llm.complete(
    user_msg, response_model=WeekPlanResult, system_prompt=PLAN_SYSTEM
)
```
Key: pass `temperature=0.3` for deterministic scheduling, use `response_model=ProposedDayPlan` for structured output.

### React Query Mutation
**Source:** `frontend/src/hooks/usePlannerSlots.ts` lines 14-60
**Apply to:** `useAiPlan.ts` hook
```typescript
const create = useMutation({
  mutationFn: (data: SlotCreateRequest) => createSlot(data),
  onSettled: () => {
    queryClient.invalidateQueries({ queryKey });
  },
});
```

### API Client Functions
**Source:** `frontend/src/api/planner.ts` lines 14-19
**Apply to:** New AI plan API functions
```typescript
export async function createSlot(data: SlotCreateRequest): Promise<PlannerTimeBlock> {
  const res = await api.post<PlannerTimeBlock>("/planner/slots", data);
  return res.data;
}
```

### External Store (localStorage persistence)
**Source:** `frontend/src/stores/plannerPageStore.ts` lines 1-38
**Apply to:** `proposalStore.ts` — same `useSyncExternalStore` pattern extended with localStorage read/write

### Tailwind Design Tokens
**Source:** `frontend/src/components/DraggableTaskChip.tsx` lines 48-54 and `ReasoningRail.tsx` line 13
**Apply to:** All proposal UI styling
- Gold accent: `text-accent-gold`, `border-accent-gold`, `border-accent-gold-pale`
- Muted text: `text-text-muted`, `text-text-dim`
- Card bg: `bg-bg-card`, rail bg: `bg-bg-rail`
- Borders: `border-border-subtle`, `border-border-default`
- Uppercase labels: `text-[10px] uppercase tracking-wider text-accent-gold`

## No Analog Found

| File | Role | Data Flow | Reason |
|------|------|-----------|--------|
| (none) | — | — | All files have strong analogs in the existing codebase |

## Metadata

**Analog search scope:** `backend/app/ai/`, `backend/app/domains/planner/`, `frontend/src/`
**Files scanned:** 14 analog files read
**Pattern extraction date:** 2026-05-26
