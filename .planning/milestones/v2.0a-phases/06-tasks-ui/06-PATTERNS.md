# Phase 6: Tasks UI (Board + List) — Pattern Map

**Mapped:** 2026-05-22
**Files analyzed:** 11 (3 new components, 6 enhanced components, 1 new hook, 1 enhanced hook)
**Analogs found:** 11 / 11 — every new file has a strong in-repo precedent

## File Classification

| New/Modified File | Role | Data Flow | Closest Analog | Match Quality |
|-------------------|------|-----------|----------------|---------------|
| `frontend/src/components/GoalFilterBar.tsx` (NEW) | component | request-response | `frontend/src/components/FitnessHeader.tsx` + `SelectPill` from `QuickAddModal.tsx` | role-match (chrome bar with dropdown) |
| `frontend/src/components/ClickToEditField.tsx` (NEW) | component (generic edit wrapper) | local-state | `frontend/src/components/InlineEdit.tsx` + `EstimatePill` from `QuickAddModal.tsx` | exact (display↔edit toggle) |
| `frontend/src/components/GoalSelectPill.tsx` (NEW) | component | request-response | `SelectPill` inside `frontend/src/components/QuickAddModal.tsx` (lines 45–101) | exact — extract & extend |
| `frontend/src/components/TaskBoard.tsx` (MOD) | component | local sort | already-existing `sortFor()` in same file (lines 37–78) | exact (in-file analog) |
| `frontend/src/components/BoardCard.tsx` (MOD) | component | optimistic UI + animation | `TaskCard.tsx` (lines 12–80, isDone styling) + `flashRejected` pattern in `TaskBoard.tsx` (lines 142–148) | role-match |
| `frontend/src/components/TaskCard.tsx` (MOD) | component | optimistic UI + animation | self (existing isDone branch lines 79–83) + DnD `transition-colors` pattern | exact (in-file analog) |
| `frontend/src/components/TaskDetailModal.tsx` (MOD) | component | request-response (PATCH) | `InlineEdit.tsx` + `CyclePill`/`SelectPill`/`EstimatePill` from `QuickAddModal.tsx` | exact composition |
| `frontend/src/components/QuickAddModal.tsx` (MOD) | component | request-response | self (lines 269–312 — pill row) | exact (in-file analog) |
| `frontend/src/pages/Tasks.tsx` (MOD) | page | URL-state + composition | `frontend/src/pages/Fitness.tsx` (lines 32–58 — useSearchParams + setter) | exact |
| `frontend/src/hooks/useGoals.ts` (NEW) | hook | request-response | `frontend/src/hooks/useGCalCalendars.ts` (entire file) | exact |
| `frontend/src/hooks/useBoardTasks.ts` (MOD optional) | hook | request-response | `frontend/src/hooks/useWeekTasks.ts` (entire file — RQ migration target) | exact |

---

## Pattern Assignments

### `GoalFilterBar.tsx` (NEW — component, request-response)

**Analog:** `frontend/src/components/QuickAddModal.tsx` (SelectPill, lines 16–101) + `frontend/src/components/FitnessHeader.tsx` (chrome-bar styling, lines 8–28).

**Pill token constants** (`QuickAddModal.tsx` lines 16–19):
```typescript
const pillBase =
  "px-2 py-0.5 rounded-lg text-[10px] cursor-pointer select-none transition-colors";
const pillIdle = `${pillBase} bg-bg-chip text-text-muted hover:bg-border-subtle`;
const pillActive = `${pillBase} bg-accent-gold-pale text-text-primary ring-1 ring-accent-gold`;
```

**Open/close + outside-click dropdown pattern** (`QuickAddModal.tsx` lines 56–101):
```typescript
const [open, setOpen] = useState(false);
const ref = useRef<HTMLDivElement>(null);

useEffect(() => {
  if (!open) return;
  function close(e: MouseEvent) {
    if (ref.current && !ref.current.contains(e.target as Node))
      setOpen(false);
  }
  document.addEventListener("mousedown", close);
  return () => document.removeEventListener("mousedown", close);
}, [open]);

return (
  <div ref={ref} className="relative">
    <button
      type="button"
      onClick={() => setOpen(!open)}
      className={open ? pillActive : pillIdle}
    >
      {value ? format(value) : "—"}
    </button>
    {open && (
      <div className="absolute top-full left-0 mt-1 bg-bg-card border border-border-default rounded-lg shadow-floating z-10 py-1 min-w-[120px]">
        {options.map((opt) => (
          <button
            key={opt}
            type="button"
            onClick={() => { onChange(opt); setOpen(false); }}
            className={`block w-full text-left px-3 py-1.5 text-[11px] hover:bg-bg-chip ${
              opt === value ? "text-text-primary font-medium" : "text-text-muted"
            }`}
          >
            {format(opt)}
          </button>
        ))}
      </div>
    )}
  </div>
);
```

**Bar layout pattern** — match `FitnessHeader.tsx` style: `border-b border-border-subtle pb-3 mb-6` for chrome that recedes below the page title. UI-SPEC §I-05 says the bar height is `py-1.5` (32px) — keep it lighter than FitnessHeader's `pb-3`.

**ARIA:** Wrap `<button>` with `aria-label="Filter tasks by goal"` (per UI-SPEC Accessibility row).

---

### `ClickToEditField.tsx` (NEW — generic component, local-state)

**Analog:** `frontend/src/components/InlineEdit.tsx` (full file) + `EstimatePill` in `QuickAddModal.tsx` (lines 103–153).

**Display↔edit toggle pattern** (`InlineEdit.tsx` lines 9–62):
```typescript
const [editing, setEditing] = useState(false);
const [draft, setDraft] = useState(value);
const inputRef = useRef<HTMLInputElement>(null);

useEffect(() => {
  if (editing) inputRef.current?.focus();
}, [editing]);

function handleKeyDown(e: React.KeyboardEvent) {
  if (e.key === "Enter") {
    e.preventDefault();
    if (draft.trim() && draft !== value) onSave(draft.trim());
    setEditing(false);
  }
  if (e.key === "Escape") {
    setDraft(value);
    setEditing(false);
  }
}

if (!editing) {
  return (
    <button
      onClick={() => setEditing(true)}
      className={`text-left w-full cursor-text ${className}`}
    >
      {value}
    </button>
  );
}

return (
  <input
    ref={inputRef}
    value={draft}
    onChange={(e) => setDraft(e.target.value)}
    onKeyDown={handleKeyDown}
    onBlur={() => { setDraft(value); setEditing(false); }}
    className="w-full bg-bg-edit border border-dashed border-border-focus rounded-sm px-2 py-1 text-sm text-text-primary focus:outline-none"
    aria-live="polite"
  />
);
```

**Numeric variant** (`EstimatePill` from `QuickAddModal.tsx` lines 103–153) — copy this for the estimate field's input filtering and commit-on-blur:
```typescript
function commit() {
  const n = parseInt(draft, 10);
  onChange(n > 0 ? n : null);
  setEditing(false);
}
// onChange filter: e.target.value.replace(/\D/g, "")
```

**Generalization for Phase 6:** `ClickToEditField` should accept `type: "text" | "date" | "time" | "number" | "custom"` and a `renderEditControl` slot for `custom` (used by Priority `CyclePill` and Goal `GoalSelectPill`). Display state uses `<button>` (focus-visible ring already global per `index.css` line 76–79). Add `border-b border-dashed border-border-subtle` on hover for the underline cue per UI-SPEC I-04.

---

### `GoalSelectPill.tsx` (NEW — component, request-response)

**Analog:** `SelectPill` extracted from `QuickAddModal.tsx` (lines 45–101) — see full excerpt above. Two changes:

1. Make it generic over `Goal` instead of `string`: accept `goals: Goal[]`, `value: string | null` (goal id), `onChange: (id: string | null) => void`.
2. Add a "None" option at top of dropdown to clear `goal_id` (UI-SPEC I-04 Goal-link row says `"None" clears`).

**Goal type to import** (`frontend/src/types/api.ts` lines 57–70):
```typescript
export interface Goal {
  id: string;
  name: string;
  description: string | null;
  why: string;
  category: string | null;
  ...
  status: string;  // filter to status !== "completed" per UI-SPEC I-05 Data row
}
```

**Format function:** `(g: Goal) => g.name` — UI-SPEC I-05 says "goal name only".

---

### `TaskBoard.tsx` MOD — Priority-dominant sort (D-03, I-01)

**Analog:** existing `sortFor()` in same file (lines 37–78). The `pending_review` and `confirmed` cases already sort priority-first; this is the template for the other columns.

**Existing template** (`TaskBoard.tsx` lines 41–45):
```typescript
case "pending_review":
case "confirmed":
  return [...tasks].sort(
    (a, b) =>
      a.priority - b.priority || b.created_at.localeCompare(a.created_at),
  );
```

**Required edit** — add priority as secondary sort within the `upcoming` segment of the `scheduled` case (preserve the overdue-first contract from UI-SPEC I-01), and switch `in_progress` / `done` / `skipped` to priority-then-recency:
```typescript
upcoming.sort((a, b) => {
  // priority first per D-03
  const byPrio = a.priority - b.priority;
  if (byPrio !== 0) return byPrio;
  const byDate = (a.scheduled_date ?? "").localeCompare(b.scheduled_date ?? "");
  if (byDate !== 0) return byDate;
  return (a.scheduled_time ?? "").localeCompare(b.scheduled_time ?? "");
});
```

**Test analog:** `frontend/src/__tests__/TaskBoard.test.tsx` lines 13–58 — `makeTask()` factory + `renderBoard()` helper. Add a new `it("sorts confirmed column priority-first then created_at desc")` test using this same harness.

---

### `BoardCard.tsx` MOD — Completion fade-out animation (D-06, I-03)

**Analog A — local "flash" state pattern** (`TaskBoard.tsx` lines 142–148, 169–173):
```typescript
const flashRejected = useCallback((taskId: string) => {
  setRejectedId(taskId);
  window.setTimeout(
    () => setRejectedId((id) => (id === taskId ? null : id)),
    600,
  );
}, []);

// applied as:
className={
  rejectedId === task.id
    ? "animate-pulse ring-1 ring-accent-red rounded-lg"
    : ""
}
```

**Analog B — done-state styling** (`TaskCard.tsx` lines 49, 83):
```typescript
className={`... ${isDone ? "opacity-50" : ""}`}
// title:
className={`text-[13px] leading-snug ${isDone ? "line-through text-text-dim" : "text-text-primary"}`}
```

**Required edit** — combine: when complete fires, briefly toggle `completing: true` via local state (before `moveLocally` removes the card) and apply `motion-safe:opacity-0 motion-safe:transition-opacity motion-safe:duration-200` to the card wrapper. After 200 ms (matches UI-SPEC I-03 timing), the optimistic state update unmounts the card from the source column. The Done column's incoming card uses the same class with the inverse keyframe.

**Reduced-motion fallback:** UI-SPEC Accessibility row mandates `motion-safe:` prefix; users with `prefers-reduced-motion` see instant state changes. This is a Tailwind v4 built-in variant — no library needed.

---

### `TaskCard.tsx` MOD — Slide-to-bottom completion animation (D-05, I-02)

**Analog:** in-file `isDone` styling (lines 49, 83). Today the card just stays in place with `opacity-50 line-through`. The new behavior adds CSS `order` + `transition-all` to slide it.

**Required edit** — add a className branch when `isDone`:
```tsx
className={`bg-bg-card ... ${borderClass} ${isDone ? "opacity-50 motion-safe:transition-all motion-safe:duration-300 motion-safe:ease-out" : ""}`}
style={{
  ...style,
  order: isDone ? 9999 : 0,  // CSS flex/grid `order` trick — done cards float to bottom
}}
```

The parent `DaySection.tsx` already wraps tasks in `<div className="space-y-2">` (line 81) — switch that to `flex flex-col gap-2` so `order` takes effect, OR keep the existing layout and rely on a parent re-sort after the optimistic update. UI-SPEC I-02 explicitly endorses both: "using CSS `order` trick or DOM reorder after transition".

**Animation token** — UI-SPEC §"Animation Tokens" suggests adding `--transition-completion: 300ms ease-out` to `frontend/src/index.css` (after line 62 alongside the existing `--transition-fast` / `--transition-reorder`). Plan should include this token addition.

---

### `TaskDetailModal.tsx` MOD — Click-to-edit fields (D-09, D-10, I-04)

**Analog:** Compose three already-existing primitives. The current modal's metadata grid is at `TaskDetailModal.tsx` lines 308–341 — each `<div>` cell becomes a `<ClickToEditField>` instance.

**Existing read-only template to replace** (`TaskDetailModal.tsx` lines 308–341):
```tsx
<div className="grid grid-cols-2 gap-3 text-xs">
  <div>
    <span className="text-text-dim block mb-1">Priority</span>
    <span className="text-text-primary">P{task.priority}</span>
  </div>
  <div>
    <span className="text-text-dim block mb-1">Estimate</span>
    <span className="text-text-primary">
      {task.estimated_minutes ? `~${task.estimated_minutes}m` : "—"}
    </span>
  </div>
  ...
</div>
```

**Replace each cell value with a click-to-edit control** (per UI-SPEC I-04 table):
| Field | Edit control source |
|-------|---------------------|
| Title (header `h2` line 213) | `InlineEdit.tsx` (preserve `font-serif text-lg`) |
| Priority | `CyclePill` from `QuickAddModal.tsx` lines 21–43 |
| Estimate | `EstimatePill` from `QuickAddModal.tsx` lines 103–153 |
| Due date / Scheduled date | `<input type="date">` (existing pattern at `TaskDetailModal.tsx` lines 234–239) |
| Scheduled time | `<input type="time">` (same styling) |
| Goal-link | `GoalSelectPill` (new, this phase) |

**Persist handler** — single function reused per field (uses the existing `updateTask` import at line 11 of TaskDetailModal):
```typescript
import { updateTask } from "../api/tasks";

async function handleFieldSave<K extends keyof Task>(field: K, value: Task[K]) {
  // optimistic update would happen here; this mirrors the runAndClose pattern
  // (lines 51–55) but does NOT close the modal — single-field edits stay open.
  await updateTask(task.id, { [field]: value });
  onUpdate();
}
```

**Existing `runAndClose` reference** (`TaskDetailModal.tsx` lines 51–55) — DO NOT use for inline edits because it closes the modal. Inline edits keep the modal open.

**Single-field-active state:** `editingField: string | null` per UI-SPEC State Management row. When a `ClickToEditField` enters edit mode, set this; siblings render display state.

---

### `QuickAddModal.tsx` MOD — Goal pill + due-date already exists (D-12, D-13, I-06)

**Analog:** in-file pill row (lines 281–312).

**Existing pill row to extend** (`QuickAddModal.tsx` lines 281–312):
```tsx
<div className="flex flex-wrap gap-1.5 items-center">
  <CyclePill value={priority} options={PRIORITIES} ... />
  <EstimatePill value={estimate} onChange={setEstimate} />
  <SelectPill value={effortLevel} options={EFFORT_LEVELS} ... />
  <SelectPill value={effortCategory} options={EFFORT_CATEGORIES} ... />
  <div className="relative">
    <input
      type="date"
      value={dueDate}
      onChange={(e) => setDueDate(e.target.value)}
      className={`${pillBase} bg-bg-chip text-text-muted w-[110px] border-none outline-none`}
      title="Due date"
    />
  </div>
</div>
```

**Required edit** — insert `<GoalSelectPill goals={goals} value={goalId} onChange={setGoalId} />` between the effort-category SelectPill and the due-date input. Add `const [goalId, setGoalId] = useState<string | null>(preview?.goal_id ?? null)` and pass it through to `createTask` (the call at lines 205–216 already accepts `goal_id`).

**Goals data source:** call the new `useGoals()` hook (see below).

---

### `Tasks.tsx` MOD — Add filter bar + URL param (I-05)

**Analog:** `frontend/src/pages/Fitness.tsx` lines 32–58 — established `useSearchParams` getter+setter pattern in this codebase.

**URL-param read+write template** (`Fitness.tsx` lines 32–58):
```typescript
const [params, setParams] = useSearchParams();
const tab = (params.get("tab") as FitnessTab) ?? "physical";

const rawDateParam = params.get("date");
const mealDate =
  rawDateParam && isValidIsoDate(rawDateParam) && rawDateParam <= today
    ? rawDateParam : today;

function setMealDate(next: string) {
  const nextParams = new URLSearchParams(params);
  if (next === today) nextParams.delete("date");
  else nextParams.set("date", next);
  setParams(nextParams, { replace: false });
}
```

**Tasks.tsx already uses this pattern for `view`** (lines 25, 70–75). Mirror it for `goal`:
```typescript
const goalFilter = searchParams.get("goal"); // null = "All goals"

function setGoalFilter(goalId: string | null) {
  const next = new URLSearchParams(searchParams);
  if (goalId) next.set("goal", goalId);
  else next.delete("goal");
  setSearchParams(next, { replace: true });
}
```

**Filter application** — apply `goal_id === goalFilter` filter inside `tasksByDay` memo (Tasks.tsx lines 58–68) and pass it down to `TaskBoard` so it can filter `board[status]` in `renderColumn` (TaskBoard.tsx lines 150–189). Either: (a) filter at the page level before passing `board` prop (cleaner, no TaskBoard signature change), or (b) add `goalFilter` prop to TaskBoard.

**Insertion point in Tasks.tsx** — between the tabs row (lines 124–157) and the content branch (line 159). Match existing `mb-4` rhythm.

---

### `useGoals.ts` (NEW — hook, request-response)

**Analog:** `frontend/src/hooks/useGCalCalendars.ts` (entire file — exact pattern, including staleTime).

**Full template to copy** (`useGCalCalendars.ts` lines 1–11):
```typescript
import { useQuery } from "@tanstack/react-query";
import { listGoals } from "../api/goals";

export function useGoals() {
  return useQuery({
    queryKey: ["goals"],
    queryFn: listGoals,
    staleTime: 60_000,  // UI-SPEC State Management says staleTime: 60_000
    refetchOnWindowFocus: true,
  });
}
```

**API function already exists** — `frontend/src/api/goals.ts` line 4 (`listGoals(): Promise<Goal[]>`). No backend work needed.

**Active-only filter** (UI-SPEC I-05): consumers should filter `data?.filter(g => g.status !== "completed")` at the use site rather than baking it into the hook (so other future consumers can choose).

---

### `useBoardTasks.ts` MOD (OPTIONAL — discretionary per CONTEXT)

**Analog:** `frontend/src/hooks/useWeekTasks.ts` (entire file — already migrated to React Query).

**Migration template** (`useWeekTasks.ts` full):
```typescript
import { useQuery } from "@tanstack/react-query";
import { listBoardTasks } from "../api/tasks";

export function useBoardTasks() {
  const { data: board, isLoading: loading, refetch } = useQuery({
    queryKey: ["boardTasks"],
    queryFn: listBoardTasks,
    initialData: EMPTY_BOARD,
  });
  return { board, loading, refresh: refetch };
}
```

**Caveat:** Current `useBoardTasks` exposes `setBoard` for optimistic moves in `TaskBoard.tsx` (lines 247, 282). React Query's equivalent is `queryClient.setQueryData(["boardTasks"], next)`. The optimistic-rollback pattern at `TaskBoard.tsx` lines 246–255 would be rewritten with `useMutation` + `onMutate`/`onError`. This is a non-trivial change — leave for a future cleanup phase unless explicitly in scope.

---

## Shared Patterns

### Pattern: Pill primitive constants (apply everywhere)

**Source:** `frontend/src/components/QuickAddModal.tsx` lines 16–19
**Apply to:** `GoalFilterBar`, `GoalSelectPill`, `ClickToEditField` (custom mode)

```typescript
const pillBase =
  "px-2 py-0.5 rounded-lg text-[10px] cursor-pointer select-none transition-colors";
const pillIdle = `${pillBase} bg-bg-chip text-text-muted hover:bg-border-subtle`;
const pillActive = `${pillBase} bg-accent-gold-pale text-text-primary ring-1 ring-accent-gold`;
```

These constants are duplicated inside `QuickAddModal.tsx`. The plan should consider extracting them to `frontend/src/components/pillTokens.ts` to avoid a third copy in new files. Alternatively: lift `SelectPill`, `CyclePill`, `EstimatePill` themselves out of `QuickAddModal.tsx` into `frontend/src/components/pills/` so both QuickAddModal and TaskDetailModal import them. Recommended.

### Pattern: Outside-click dismiss on dropdowns

**Source:** `frontend/src/components/QuickAddModal.tsx` lines 56–67 (also in `InlineTaskInput.tsx` lines 67–80)
**Apply to:** `GoalFilterBar`, `GoalSelectPill`, anywhere a popover opens

```typescript
useEffect(() => {
  if (!open) return;
  function close(e: MouseEvent) {
    if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
  }
  document.addEventListener("mousedown", close);
  return () => document.removeEventListener("mousedown", close);
}, [open]);
```

### Pattern: Optimistic update with rollback

**Source:** `frontend/src/components/TaskBoard.tsx` lines 246–256
**Apply to:** All click-to-edit field saves in `TaskDetailModal`

```typescript
const before = board;
setBoard(moveLocally(board, task.id, fromColumn, toColumn, patch));
try {
  await updateTask(task.id, { status: toColumn, ...patch });
  await refresh();
} catch {
  setBoard(before);
  flashRejected(task.id);
}
```

For TaskDetailModal: snapshot the field, optimistically set `task.{field}`, call `updateTask`, revert on error. Use a toast/inline message per UI-SPEC Copywriting row: `"Could not save changes. Please try again."`

### Pattern: Animation tokens via CSS custom properties + motion-safe

**Source:** `frontend/src/index.css` lines 60–62
**Apply to:** All new transitions in this phase

```css
--transition-fast: 120ms ease-out;
--transition-reorder: 160ms ease-out;
/* ADD per UI-SPEC §Animation Tokens: */
--transition-completion: 300ms ease-out;
```

Tailwind classes: prefer `motion-safe:transition-all motion-safe:duration-300 motion-safe:ease-out` so users with `prefers-reduced-motion` opt out. **No animation library needed** — UI-SPEC I-02/I-03 explicitly says "CSS transitions only (no framer-motion)". `@dnd-kit/utilities` already provides `CSS.Translate.toString(transform)` (used in `TaskCard.tsx` line 24, `BoardCard.tsx` line 36) for any drag-related transforms.

### Pattern: Test harness for board-level components

**Source:** `frontend/src/__tests__/TaskBoard.test.tsx` lines 1–58
**Apply to:** Any new test for sort changes, filter behavior, modal field edits

```typescript
vi.mock("../api/tasks", () => ({
  listBoardTasks: vi.fn(),
  updateTask: vi.fn(),
  ...
}));

function makeTask(overrides: Partial<Task>): Task { ... }

const emptyBoard: BoardTasks = { pending_review: [], confirmed: [], ... };

function renderBoard(board: BoardTasks) {
  return render(<TaskBoard board={board} setBoard={vi.fn()} ... />);
}
```

### Pattern: ARIA + focus management on modal controls

**Source:** `frontend/src/components/InlineEdit.tsx` line 55 (`aria-live="polite"`), `frontend/src/components/TaskCard.tsx` lines 58–65 (button + Enter/Space activation)
**Apply to:** `ClickToEditField` (display-state button), `GoalFilterBar` (`aria-label="Filter tasks by goal"`), completion checkbox (`aria-label="Mark {title} complete"` — already in `TaskCard.tsx` per existing pattern).

---

## No Analog Found

None. Every new file in this phase has a strong in-repo analog.

---

## Library Decision (Claude's Discretion — D-Animation)

**Decision: CSS transitions + `motion-safe:` Tailwind v4 variant. No new library.**

**Rationale:**
1. UI-SPEC I-02 and I-03 **explicitly mandate CSS-only**: "Library: CSS transitions only (no framer-motion)."
2. The codebase already uses `transition-colors`, `transition-all`, `animate-pulse` (e.g., `TaskBoard.tsx` line 171) and the index.css token system.
3. `@dnd-kit/core` + `@dnd-kit/utilities` are already installed for drag transforms; no other animation lib is in `package.json`.
4. Adding framer-motion would conflict with the bundle-size restraint visible across the project.

**Implementation:** Add `--transition-completion: 300ms ease-out` to `frontend/src/index.css` line 63, use `motion-safe:` prefix on every new animation class, leverage CSS `order` for slide-to-bottom (Tasks UI-SPEC I-02 endorses).

---

## Metadata

**Analog search scope:** `frontend/src/components/`, `frontend/src/hooks/`, `frontend/src/pages/`, `frontend/src/api/`, `frontend/src/__tests__/`
**Files scanned:** ~25 components, ~30 hooks, all relevant pages, tests
**Pattern extraction date:** 2026-05-22
