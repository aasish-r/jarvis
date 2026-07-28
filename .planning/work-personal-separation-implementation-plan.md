# Work / Personal Separation Implementation Plan

## Objective

Add a first-class `life_area` dimension across goals, tasks, and planner blocks so the app can separate Work and Personal activity without overloading existing fields.

This plan is designed for parallel implementation by sub-agents. Each workstream has clear ownership, files, contracts, dependencies, and verification steps.

## Core Product Decision

Use one explicit field everywhere:

```ts
type LifeArea = "work" | "personal";
```

Do not reuse these existing fields:

- `Goal.category`: topical category such as finance, health, career.
- `Task.effort_category`: activity shape such as deep_work, admin, exercise.
- `TimeBlock.block_type`: planner slot kind such as task, focus, break, personal.
- `life_area`: identity/context boundary: work or personal.

## Target Behavior

- Goals have `life_area` and optional `parent_goal_id`.
- Sub-goals may cross areas. Example: `Financial independence` is Personal, while `Salary hike` and `Promotion readiness` are Work descendants.
- Tasks have explicit `life_area`.
- Tasks default to their selected goal's `life_area`, but users can override.
- Planner `TimeBlock` has explicit `life_area`.
- Dragging a task into the planner creates a block using the task's `life_area`.
- Manual planner slot creation requires or defaults a clear `life_area` choice.
- AI planner proposed blocks include `life_area` and persist it when accepted.
- Mixed linked tasks do not auto-flip block area. The block owns one explicit `life_area`; UI should warn if linked tasks disagree.

## Shared Contract

All agents must use these exact names and values.

### Backend Literals

```py
LifeArea = Literal["work", "personal"]
```

### Frontend Type

```ts
export type LifeArea = "work" | "personal";
```

### Model Fields

```text
goals.life_area          string, non-null, default "personal"
goals.parent_goal_id     nullable FK goals.id
tasks.life_area          string, non-null, default "personal"
time_blocks.life_area    string, non-null, default "personal"
```

### API Fields

Add `life_area` to:

- `GoalCreate`, `GoalUpdate`, `GoalResponse`
- `TaskCreate`, `TaskUpdate`, `TaskResponse`, `ParsedTaskResponse`
- `TaskSummaryOut`
- `SlotCreateRequest`, `SlotUpdateRequest`, `TimeBlockOut`
- AI `ParsedTask`, `ProposedBlock`, and any AI day-plan response types

Add `parent_goal_id` to:

- `GoalCreate`, `GoalUpdate`, `GoalResponse`

### Defaults

- Existing rows should migrate to `personal`.
- New standalone goal defaults to `personal` unless UI/user chooses `work`.
- New sub-goal defaults to parent goal's `life_area`, but can be changed.
- New task defaults to selected goal's `life_area` if `goal_id` is provided and no explicit `life_area` is sent.
- New task with no goal defaults to `personal` unless UI/user chooses `work`.
- New planner block from task defaults to that task's `life_area`.
- New manual planner block defaults to selected UI toggle, initially `work` during work hours or `personal` outside work hours only if the UI already has an obvious rule; otherwise default to `personal` and make it visible.

## Parallel Workstreams

### Agent 1: Backend Schema and Domain Contract

Purpose: Add persistence, schemas, and service-level defaulting.

Owned files:

- `backend/app/domains/goals/models.py`
- `backend/app/domains/goals/schemas.py`
- `backend/app/domains/goals/service.py`
- `backend/app/domains/tasks/models.py`
- `backend/app/domains/tasks/schemas.py`
- `backend/app/domains/tasks/service.py`
- `backend/app/domains/planner/models.py`
- `backend/app/domains/planner/schemas.py`
- `backend/app/domains/planner/service.py`
- `backend/app/domains/planner/compute_day.py`
- new Alembic migration under `backend/alembic/versions/`

Implementation details:

- Add `life_area` to `Goal`, `Task`, and `TimeBlock` SQLAlchemy models.
- Add `parent_goal_id` to `Goal` model as nullable self-FK.
- Add schema literals with validation: only `work` and `personal`.
- In goal creation/update, validate `parent_goal_id` belongs to the current user when present.
- Prevent a goal from being its own parent.
- If feasible in this pass, prevent simple cycles when changing `parent_goal_id`.
- In task creation/update, if `goal_id` changes and request does not include `life_area`, derive `life_area` from the goal.
- In planner slot creation, if `life_area` is omitted and tasks are linked, derive from linked tasks when all linked tasks share one area.
- If linked tasks have mixed areas and no explicit `life_area`, default to `personal` or reject with a clear validation message. Preferred: require explicit `life_area` for mixed task links.
- Ensure `compute_day` returns `life_area` for `scheduled_blocks` and `unscheduled_tasks`.

Tests to add or update:

- `backend/tests/domains/test_goals.py`
- `backend/tests/domains/test_tasks.py`
- `backend/tests/domains/test_planner_slot_crud.py`
- `backend/tests/domains/test_planner_compute_day.py`

Verification commands:

```bash
cd backend && pytest tests/domains/test_goals.py tests/domains/test_tasks.py tests/domains/test_planner_slot_crud.py tests/domains/test_planner_compute_day.py
```

Dependencies:

- None. This is the first contract-defining stream.

Blocks:

- Frontend and AI agents need the final API field names from this stream.

### Agent 2: AI Extraction and Day Planner

Purpose: Make AI-produced tasks and planner blocks aware of `life_area`.

Owned files:

- `backend/app/ai/schemas.py`
- `backend/app/ai/task_parser.py`
- `backend/app/ai/prompts.py`
- `backend/app/ai/day_planner.py`
- `backend/app/ai/goal_decomposer.py` if it creates goal structures
- `backend/app/domains/tasks/router.py` if parse response conversion needs updates
- `backend/app/domains/planner/router.py` if AI plan endpoint schemas need updates

Implementation details:

- Add `life_area` to `ParsedTask` and `ProposedBlock`.
- Update task parsing prompt to classify the task as `work` or `personal`.
- Include available goal names, ids, and life areas in the prompt context where available.
- Update day planner prompt to preserve task life area when scheduling tasks.
- For proposed non-task blocks, instruct the model to choose `work` or `personal` explicitly.
- When converting AI proposed block to slot create data, include `life_area`.
- Keep fallback behavior deterministic if old model output lacks the field during transition: derive from linked tasks if possible; otherwise use `personal`.

Tests to add or update:

- `backend/tests/test_task_parser.py`
- `backend/tests/test_day_planner.py`
- `backend/tests/ai/test_extraction_schemas.py`
- `backend/tests/ai/test_prompts.py`

Verification commands:

```bash
cd backend && pytest tests/test_task_parser.py tests/test_day_planner.py tests/ai/test_extraction_schemas.py tests/ai/test_prompts.py
```

Dependencies:

- Can start after shared contract is accepted.
- Should coordinate with Agent 1 on exact schema names.

### Agent 3: Frontend Shared Types and Utilities

Purpose: Update TypeScript contracts and add small reusable UI helpers so feature agents do not duplicate chip logic.

Owned files:

- `frontend/src/types/api.ts`
- `frontend/src/api/goals.ts`
- `frontend/src/api/tasks.ts`
- `frontend/src/api/planner.ts`
- optional new helper: `frontend/src/lib/lifeArea.ts`
- optional new component: `frontend/src/components/LifeAreaChip.tsx`
- optional tests for helper/chip

Implementation details:

- Export `LifeArea` type.
- Add `life_area` and `parent_goal_id` to API interfaces.
- Add a small shared `LifeAreaChip` that renders Work and Personal with consistent warm Jarvis styling.
- Add helper labels/classes in one place if useful.
- Keep implementation minimal; avoid large design-system refactors.

Tests to add or update:

- Add a focused component test if `LifeAreaChip` is created.
- Update failing type-driven tests that construct `Goal`, `Task`, `PlannerTaskSummary`, or `PlannerTimeBlock` fixtures.

Verification commands:

```bash
cd frontend && npm test -- --run
```

Dependencies:

- Can run in parallel after Agent 1 publishes final field names.

Blocks:

- Agents 4, 5, and 6 depend on the frontend type additions.

### Agent 4: Goals UI and Goal Hierarchy

Purpose: Let users create, edit, view, and filter goals by life area while supporting cross-area sub-goals.

Owned files:

- `frontend/src/pages/Goals.tsx`
- `frontend/src/components/CreateGoalForm.tsx`
- `frontend/src/components/GoalCard.tsx`
- `frontend/src/components/GoalFilterBar.tsx` only if reused or extended
- `frontend/src/hooks/useGoals.ts`
- goal tests under `frontend/src/__tests__/`

Implementation details:

- Add Work/Personal selection to goal creation.
- Add optional parent goal selection for creating a sub-goal.
- Default sub-goal `life_area` from parent, but make it editable.
- Render goals as a shallow tree: parent goals first, children nested under their parent.
- Show `LifeAreaChip` on every goal card.
- For a child whose `life_area` differs from parent, show a subtle cross-area cue, not an error.
- Keep existing single-column Jarvis goals layout unless the tree needs small indentation.
- Preserve active/inactive behavior.

Tests to add or update:

- `frontend/src/__tests__/CreateGoalForm.test.tsx`
- `frontend/src/__tests__/GoalCard.test.tsx`
- add page-level test if existing setup supports it

Verification commands:

```bash
cd frontend && npm test -- --run src/__tests__/CreateGoalForm.test.tsx src/__tests__/GoalCard.test.tsx
```

Dependencies:

- Agent 3 for types/chip.
- Agent 1 for backend API once integrated.

### Agent 5: Tasks UI and Task Defaulting

Purpose: Expose task `life_area`, default from goal selection, and allow filtering/visibility across week and board views.

Owned files:

- `frontend/src/pages/Tasks.tsx`
- `frontend/src/components/TaskDetailModal.tsx`
- `frontend/src/components/TaskCard.tsx`
- `frontend/src/components/DraggableTaskChip.tsx`
- `frontend/src/components/QuickAddModal.tsx`
- `frontend/src/components/InlineTaskInput.tsx`
- `frontend/src/components/GoalFilterBar.tsx` if adding area filters near goal filters
- task tests under `frontend/src/__tests__/`

Implementation details:

- Add Work/Personal selector to quick add and detail modal.
- When user selects a goal in task UI, default `life_area` to the selected goal's `life_area` unless the user already manually changed it.
- Show `LifeAreaChip` on task cards and draggable chips.
- Add task page filter: `All`, `Work`, `Personal`. This should combine with existing goal filter.
- Preserve existing board/week behavior.
- Ensure `TaskRail` receives life area through `PlannerTaskSummary` and converted `Task` objects.

Tests to add or update:

- `frontend/src/__tests__/TaskDetailModal.test.tsx`
- `frontend/src/__tests__/TaskCard.test.tsx`
- `frontend/src/__tests__/TaskBoard.test.tsx`
- `frontend/src/__tests__/QuickAddModal.test.tsx`

Verification commands:

```bash
cd frontend && npm test -- --run src/__tests__/TaskDetailModal.test.tsx src/__tests__/TaskCard.test.tsx src/__tests__/QuickAddModal.test.tsx
```

Dependencies:

- Agent 3 for frontend types/chip.
- Agent 1 for backend API.

### Agent 6: Planner UI and Slot Editing

Purpose: Carry Work/Personal into planner rail, grid blocks, manual slot creation, slot editing, and AI proposals.

Owned files:

- `frontend/src/pages/Planner.tsx`
- `frontend/src/components/TaskRail.tsx`
- `frontend/src/components/TimeGrid.tsx`
- `frontend/src/components/GridBlock.tsx`
- `frontend/src/components/ManualSlotPopover.tsx`
- `frontend/src/components/SlotEditor.tsx`
- `frontend/src/components/ProposedBlock.tsx`
- `frontend/src/components/ReasoningRail.tsx`
- `frontend/src/components/ReasoningTimeline.tsx`
- `frontend/src/hooks/useAiPlan.ts`
- planner tests under `frontend/src/__tests__/components/`

Implementation details:

- Add Work/Personal selector to `ManualSlotPopover`.
- Add Work/Personal selector to `SlotEditor`.
- Show `LifeAreaChip` inside `GridBlock` and `ProposedBlock`.
- Color block left edge by `life_area`, while keeping block type as a neutral chip.
- When dragging a task into the planner, include `life_area: task.life_area` in `createSlot`.
- When accepting AI proposals, include `life_area` in `SlotCreateRequest`.
- Add planner filter tabs: `All`, `Work`, `Personal`; filter scheduled blocks, proposed blocks, and task rail if it feels natural. Minimum: filter scheduled/proposed blocks.
- Detect mixed linked tasks in slot editor and show a warning: `Linked tasks include both work and personal. This block is marked Work/Personal.`
- Do not rename existing `block_type="personal"` in this pass.

Tests to add or update:

- `frontend/src/__tests__/components/TimeGridManualSlot.test.tsx`
- `frontend/src/__tests__/components/SlotEditor.test.tsx`
- `frontend/src/__tests__/components/ProposedBlock.test.tsx`
- `frontend/src/__tests__/hooks/useOpenTasks.test.tsx`

Verification commands:

```bash
cd frontend && npm test -- --run src/__tests__/components/TimeGridManualSlot.test.tsx src/__tests__/components/SlotEditor.test.tsx src/__tests__/components/ProposedBlock.test.tsx
```

Dependencies:

- Agent 3 for frontend types/chip.
- Agent 1 for `DayPlan`/slot API shape.
- Agent 2 for AI proposal shape.

### Agent 7: Integration QA and Migration Safety

Purpose: Run end-to-end verification, resolve contract mismatches, and document any follow-ups.

Owned files:

- No primary ownership. This agent reviews and patches integration points only after other streams land.
- May update tests and docs.

Integration checklist:

- Existing data migrates with non-null `life_area` values.
- Goals list loads for old rows.
- Goal create/edit sends and receives `life_area`.
- Task create/edit sends and receives `life_area`.
- Task parser returns `life_area`.
- Planner day endpoint returns `life_area` for scheduled blocks and unscheduled tasks.
- Drag task to planner creates slot with matching task `life_area`.
- Manual slot creation persists selected `life_area`.
- Slot editor updates `life_area`.
- AI proposal accepts into a block with `life_area`.
- Work/personal filters work independently of goal filters.
- No UI treats `block_type="personal"` as equivalent to `life_area="personal"`.

Verification commands:

```bash
cd backend && pytest
cd frontend && npm test -- --run
cd frontend && npm run build
```

Dependencies:

- Runs after Agents 1 through 6.

## Suggested Sub-Agent Prompts

Use these prompts directly when launching agents. Each agent should read this plan and only edit owned files unless necessary.

### Prompt: Agent 1 Backend Schema

Implement Agent 1 from `.planning/work-personal-separation-implementation-plan.md`. Add `life_area` and goal hierarchy persistence/contracts across goals, tasks, and planner. Own backend model/schema/service/migration files only. Preserve existing behavior, add tests listed in the plan, and run the specified backend pytest subset. Return changed files, test results, and any contract notes.

### Prompt: Agent 2 AI

Implement Agent 2 from `.planning/work-personal-separation-implementation-plan.md`. Update AI schemas, prompts, task parser, and day planner so parsed tasks and proposed blocks include `life_area`. Preserve deterministic fallbacks. Add/update the listed tests and run the specified pytest subset. Return changed files, test results, and any fallback behavior.

### Prompt: Agent 3 Frontend Types

Implement Agent 3 from `.planning/work-personal-separation-implementation-plan.md`. Update frontend API types and add minimal shared life-area UI/helper code. Avoid touching feature UI beyond fixture/type fixes. Run frontend tests or the smallest relevant subset. Return changed files and contract notes for downstream UI agents.

### Prompt: Agent 4 Goals UI

Implement Agent 4 from `.planning/work-personal-separation-implementation-plan.md`. Add Work/Personal and parent-goal support to the goals UI, using shared types/components from Agent 3. Keep the existing warm single-column style. Add/update goal tests and run the specified subset. Return changed files, screenshots if available, and test results.

### Prompt: Agent 5 Tasks UI

Implement Agent 5 from `.planning/work-personal-separation-implementation-plan.md`. Add Work/Personal support to task creation, detail editing, cards/chips, and filtering. Default from selected goal unless manually overridden. Add/update task tests and run the specified subset. Return changed files and test results.

### Prompt: Agent 6 Planner UI

Implement Agent 6 from `.planning/work-personal-separation-implementation-plan.md`. Add Work/Personal support to planner rail, grid blocks, manual slot popover, slot editor, AI proposals, and acceptance flow. Do not conflate `block_type="personal"` with `life_area="personal"`. Add/update planner tests and run the specified subset. Return changed files and test results.

### Prompt: Agent 7 Integration QA

Implement Agent 7 from `.planning/work-personal-separation-implementation-plan.md` after other agents land. Run backend and frontend full tests/build, fix integration mismatches, and document remaining follow-ups. Do not refactor unrelated code. Return final verification status.

## Merge Order

Recommended order to reduce conflicts:

1. Agent 1 backend schema and contract.
2. Agent 3 frontend shared types and chip.
3. Agent 2 AI, Agent 4 goals UI, Agent 5 tasks UI, and Agent 6 planner UI in parallel.
4. Agent 7 integration QA.

## Design References

- `.planning/sketches/work-personal-separation/001-goals-hierarchy.html`
- `.planning/sketches/work-personal-separation/002-tasks-segmentation.html`
- `.planning/sketches/work-personal-separation/003-planner-segmentation.html`

## Non-Goals For First Pass

- Do not add more life areas beyond `work` and `personal`.
- Do not rename `TimeBlock.block_type="personal"` yet.
- Do not implement many-to-many goal links for tasks.
- Do not build a full goal graph visualization.
- Do not add organization/workspace/team concepts.

## Open Product Questions

- Should standalone tasks default to `personal` or should the UI remember the last selected area?
- Should planner area filters hide the task rail too, or only the calendar blocks?
- Should completed tasks preserve historical `life_area` even if their goal changes later? Recommended: yes, tasks own their explicit value.
- Should parent goal completion aggregate child goals? Recommended: not in this pass.
