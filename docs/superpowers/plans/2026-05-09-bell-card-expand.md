# Bell Card Expand Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Click a suggestion in the notification bar (`BellDropdown`) to expand it in place and show parsed details (priority, estimate, effort, dates, AI reasoning), without opening a modal or making a new API call.

**Architecture:** Lift expanded state to `BellDropdown` (`expandedId: string | null`) so only one suggestion is expanded at a time. `BellCard` gains `expanded` + `onToggleExpand` props and a chevron on its metadata row; clicking the row toggles expansion. A colocated `SuggestionDetails` component type-dispatches on `suggestion.type` and renders a grid for `task` or a generic key/value list for everything else.

**Tech Stack:** React 19, TypeScript (strict), Tailwind CSS v4, Vitest + React Testing Library. No backend changes.

**Spec:** `docs/superpowers/specs/2026-05-09-bell-card-expand-design.md`

---

## File Structure

- **Modify** `frontend/src/components/BellCard.tsx` — add `expanded`/`onToggleExpand` props, chevron, metadata-row click-to-toggle, details region, and colocated `SuggestionDetails` subcomponent (~80 lines added).
- **Modify** `frontend/src/components/BellDropdown.tsx` — lift `expandedId` state, wire props, reset on dropdown close.
- **Create** `frontend/src/__tests__/BellCard.test.tsx` — unit tests for expand/collapse, single-open invariant, button click isolation.

No new dependencies. No changes to API types, hooks, or backend.

---

## Task 1: BellCard expand prop + chevron affordance

**Files:**
- Modify: `frontend/src/components/BellCard.tsx`
- Modify: `frontend/src/components/BellDropdown.tsx`
- Create: `frontend/src/__tests__/BellCard.test.tsx`

This task adds the expand toggle mechanism — props, chevron, click handler — but does NOT render the details content yet. That comes in Task 2. This separation lets us verify wiring before adding the presentation logic.

- [ ] **Step 1: Write the failing test**

Create `frontend/src/__tests__/BellCard.test.tsx`:

```tsx
import { render, screen, fireEvent } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { BellCard } from "../components/BellCard";
import type { Suggestion } from "../types/api";

function makeSuggestion(overrides: Partial<Suggestion> = {}): Suggestion {
  return {
    id: "s1",
    type: "task",
    body_text: "Write the quarterly report",
    parsed_data: {
      priority: 4,
      estimated_minutes: 90,
      effort_level: "high",
      effort_category: "deep",
      due_date: "2026-05-15",
      scheduled_date: "2026-05-12",
      scheduled_time: "14:00",
      ai_reasoning: "Blocked by two other tasks; high leverage.",
    },
    goal_id: null,
    goal_name: null,
    input_source_id: null,
    created_at: "2026-05-09T12:00:00Z",
    ...overrides,
  };
}

describe("BellCard", () => {
  it("calls onToggleExpand when metadata row is clicked", () => {
    const onToggleExpand = vi.fn();
    render(
      <BellCard
        suggestion={makeSuggestion()}
        expanded={false}
        onToggleExpand={onToggleExpand}
        onApprove={vi.fn()}
        onDismiss={vi.fn()}
        onEdit={vi.fn()}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: /show details/i }));
    expect(onToggleExpand).toHaveBeenCalledTimes(1);
  });

  it("does not call onToggleExpand when Approve is clicked", () => {
    const onToggleExpand = vi.fn();
    const onApprove = vi.fn();
    render(
      <BellCard
        suggestion={makeSuggestion()}
        expanded={false}
        onToggleExpand={onToggleExpand}
        onApprove={onApprove}
        onDismiss={vi.fn()}
        onEdit={vi.fn()}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: /approve/i }));
    expect(onApprove).toHaveBeenCalledTimes(1);
    expect(onToggleExpand).not.toHaveBeenCalled();
  });
});
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd frontend && npm test -- --run src/__tests__/BellCard.test.tsx`
Expected: FAIL. TypeScript errors about missing `expanded` and `onToggleExpand` props, or the "show details" button is not found.

- [ ] **Step 3: Update BellCard props and add chevron/toggle**

Replace the entire contents of `frontend/src/components/BellCard.tsx` with:

```tsx
import type { Suggestion } from "../types/api";
import { InlineEdit } from "./InlineEdit";

interface Props {
  suggestion: Suggestion;
  expanded: boolean;
  onToggleExpand: () => void;
  onApprove: () => void;
  onDismiss: () => void;
  onEdit: (bodyText: string) => void;
}

export function BellCard({
  suggestion,
  expanded,
  onToggleExpand,
  onApprove,
  onDismiss,
  onEdit,
}: Props) {
  const isHighPriority =
    typeof suggestion.parsed_data["priority"] === "number" &&
    (suggestion.parsed_data["priority"] as number) >= 4;

  const timeAgo = formatTimeAgo(suggestion.created_at);
  const detailsId = `bell-details-${suggestion.id}`;

  return (
    <div
      className={`px-4 py-3 border-b border-border-subtle ${
        isHighPriority ? "border-l-[3px] border-l-accent-red" : ""
      }`}
      tabIndex={0}
      onKeyDown={(e) => {
        if (e.key === "Enter") onApprove();
        if (e.key === "Escape") onDismiss();
      }}
      role="article"
      aria-label={`${suggestion.type}: ${suggestion.body_text}`}
    >
      <button
        type="button"
        onClick={onToggleExpand}
        aria-expanded={expanded}
        aria-controls={detailsId}
        aria-label={expanded ? "Hide details" : "Show details"}
        className="flex items-center gap-2 mb-1 w-full text-left hover:text-text-primary"
      >
        <span className="text-[9px] uppercase tracking-[0.1em] text-text-dim font-sans">
          {suggestion.type}
        </span>
        {isHighPriority && (
          <span className="text-[9px] uppercase tracking-[0.1em] text-accent-red font-medium">
            High priority
          </span>
        )}
        {suggestion.input_source_id && (
          <span className="text-[9px] text-text-dim">· from journal</span>
        )}
        <span className="text-[9px] text-text-dim">· {timeAgo}</span>
        <span
          aria-hidden="true"
          className="ml-auto text-[10px] text-text-dim"
        >
          {expanded ? "▾" : "▸"}
        </span>
      </button>

      <div className="mb-2">
        <InlineEdit
          value={suggestion.body_text}
          onSave={onEdit}
          className="text-sm text-text-primary"
        />
      </div>

      {suggestion.goal_name && (
        <p className="text-[11px] text-accent-gold mb-2">
          ↳ linked to {suggestion.goal_name}
        </p>
      )}

      <div className="flex items-center gap-2">
        <button
          onClick={onApprove}
          className="px-3 py-1.5 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md hover:bg-bg-button-primary-hover active:bg-bg-button-primary-active"
        >
          ✓ Approve
        </button>
        <button
          onClick={onDismiss}
          className="px-3 py-1.5 border border-border-default text-text-muted text-xs rounded-md hover:bg-bg-chip"
        >
          ✕
        </button>
      </div>
    </div>
  );
}

function formatTimeAgo(isoDate: string): string {
  const diff = Date.now() - new Date(isoDate).getTime();
  const minutes = Math.floor(diff / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  return `${Math.floor(hours / 24)}d ago`;
}
```

- [ ] **Step 4: Update BellDropdown to pass expand props**

In `frontend/src/components/BellDropdown.tsx`, add `useState` for expanded id and pass it through. Replace the top `useState` import and the `suggestions.map(...)` body.

At the top, replace the `useState` import line and the state declarations so they look like:

```tsx
import { useEffect, useRef, useState } from "react";
import { useSuggestions } from "../hooks/useSuggestions";
import { BellCard } from "./BellCard";

export function BellDropdown() {
  const { suggestions, count, approve, dismiss, edit } = useSuggestions();
  const [open, setOpen] = useState(false);
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const ref = useRef<HTMLDivElement>(null);
```

Replace the `useEffect` that handles outside click so it also resets `expandedId` when closing (inside the existing `handleClick` body). Change the inner block to:

```tsx
    function handleClick(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) {
        setOpen(false);
        setExpandedId(null);
      }
    }
```

Also update the Escape handler to reset:

```tsx
    function handleKey(e: KeyboardEvent) {
      if (e.key === "Escape") {
        setOpen(false);
        setExpandedId(null);
      }
    }
```

And update the bell-button click so it resets expanded state when toggling closed:

```tsx
      <button
        onClick={() => {
          const next = !open;
          setOpen(next);
          if (!next) setExpandedId(null);
        }}
```

Replace the `suggestions.map((s) => (...))` block to pass the new props:

```tsx
            suggestions.map((s) => (
              <BellCard
                key={s.id}
                suggestion={s}
                expanded={expandedId === s.id}
                onToggleExpand={() =>
                  setExpandedId((prev) => (prev === s.id ? null : s.id))
                }
                onApprove={() => approve(s.id)}
                onDismiss={() => dismiss(s.id)}
                onEdit={(text) => edit(s.id, text)}
              />
            ))
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `cd frontend && npm test -- --run src/__tests__/BellCard.test.tsx`
Expected: PASS (2 tests).

- [ ] **Step 6: Type-check**

Run: `cd frontend && npx tsc --noEmit`
Expected: no type errors.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/components/BellCard.tsx frontend/src/components/BellDropdown.tsx frontend/src/__tests__/BellCard.test.tsx
git commit -m "feat(bell): add expand toggle to notification suggestions"
```

---

## Task 2: Render details when expanded

**Files:**
- Modify: `frontend/src/components/BellCard.tsx`
- Modify: `frontend/src/__tests__/BellCard.test.tsx`

Now add the details region that renders parsed_data. The `SuggestionDetails` subcomponent stays colocated in `BellCard.tsx`.

- [ ] **Step 1: Add failing tests for details rendering**

Append these tests to the `describe("BellCard", ...)` block in `frontend/src/__tests__/BellCard.test.tsx`:

```tsx
  it("does not render details when collapsed", () => {
    render(
      <BellCard
        suggestion={makeSuggestion()}
        expanded={false}
        onToggleExpand={vi.fn()}
        onApprove={vi.fn()}
        onDismiss={vi.fn()}
        onEdit={vi.fn()}
      />,
    );
    expect(screen.queryByText(/Priority/)).not.toBeInTheDocument();
  });

  it("renders task details grid when expanded", () => {
    render(
      <BellCard
        suggestion={makeSuggestion()}
        expanded={true}
        onToggleExpand={vi.fn()}
        onApprove={vi.fn()}
        onDismiss={vi.fn()}
        onEdit={vi.fn()}
      />,
    );
    expect(screen.getByText("Priority")).toBeInTheDocument();
    expect(screen.getByText("P4")).toBeInTheDocument();
    expect(screen.getByText("~90m")).toBeInTheDocument();
    expect(screen.getByText("high · deep")).toBeInTheDocument();
    expect(screen.getByText("2026-05-15")).toBeInTheDocument();
    expect(screen.getByText("2026-05-12 14:00")).toBeInTheDocument();
    expect(
      screen.getByText(/Blocked by two other tasks/),
    ).toBeInTheDocument();
  });

  it("renders em-dashes for missing task fields", () => {
    render(
      <BellCard
        suggestion={makeSuggestion({
          parsed_data: { priority: 2 },
        })}
        expanded={true}
        onToggleExpand={vi.fn()}
        onApprove={vi.fn()}
        onDismiss={vi.fn()}
        onEdit={vi.fn()}
      />,
    );
    expect(screen.getByText("P2")).toBeInTheDocument();
    // Estimate, Effort, Due date, Scheduled should all be em-dash
    const dashes = screen.getAllByText("—");
    expect(dashes.length).toBeGreaterThanOrEqual(4);
  });

  it("renders generic key/value list for non-task types", () => {
    render(
      <BellCard
        suggestion={makeSuggestion({
          type: "fitness",
          parsed_data: {
            exercise_name: "deadlift",
            duration_minutes: 45,
            is_pr: true,
          },
        })}
        expanded={true}
        onToggleExpand={vi.fn()}
        onApprove={vi.fn()}
        onDismiss={vi.fn()}
        onEdit={vi.fn()}
      />,
    );
    expect(screen.getByText(/Exercise name/)).toBeInTheDocument();
    expect(screen.getByText("deadlift")).toBeInTheDocument();
    expect(screen.getByText("45")).toBeInTheDocument();
    expect(screen.getByText("true")).toBeInTheDocument();
  });
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd frontend && npm test -- --run src/__tests__/BellCard.test.tsx`
Expected: FAIL on the four new tests — the details region doesn't exist yet.

- [ ] **Step 3: Add SuggestionDetails and render it when expanded**

In `frontend/src/components/BellCard.tsx`, add a `SuggestionDetails` subcomponent and a rendering of it. Add the details block between the goal-name line and the Approve/Dismiss row, and add the component below `formatTimeAgo`.

First, insert the details rendering after the `{suggestion.goal_name && (...)}` block and before the `<div className="flex items-center gap-2">` row (use the `detailsId` already declared above):

```tsx
      {expanded && (
        <div
          id={detailsId}
          className="mb-3 p-3 bg-bg-page rounded border border-border-subtle"
        >
          <SuggestionDetails
            type={suggestion.type}
            parsedData={suggestion.parsed_data}
          />
        </div>
      )}
```

Then add the `SuggestionDetails` component and a label map at the bottom of the file (below `formatTimeAgo`):

```tsx
const FIELD_LABELS: Record<string, string> = {
  // task
  priority: "Priority",
  estimated_minutes: "Estimate",
  effort_level: "Effort level",
  effort_category: "Effort category",
  due_date: "Due date",
  scheduled_date: "Scheduled date",
  scheduled_time: "Scheduled time",
  goal_id: "Goal id",
  ai_reasoning: "AI reasoning",
  title: "Title",
  description: "Description",
  // fitness
  log_type: "Log type",
  exercise_name: "Exercise name",
  duration_minutes: "Duration (min)",
  value: "Value",
  unit: "Unit",
  is_pr: "Personal record",
  body_weight_kg: "Body weight (kg)",
  notes: "Notes",
  // nutrition
  meal_type: "Meal type",
  calories: "Calories",
  water_ml: "Water (ml)",
  is_cheat_meal: "Cheat meal",
  // sleep
  bed_time: "Bed time",
  wake_time: "Wake time",
  quality_score: "Quality score",
  nap_minutes: "Nap (min)",
  // mental
  session_type: "Session type",
  mood_score: "Mood score",
};

function humanizeKey(key: string): string {
  return FIELD_LABELS[key] ?? key.replace(/_/g, " ");
}

function formatValue(v: unknown): string {
  if (v === null || v === undefined || v === "") return "—";
  if (typeof v === "boolean") return v ? "true" : "false";
  return String(v);
}

interface DetailsProps {
  type: string;
  parsedData: Record<string, unknown>;
}

function SuggestionDetails({ type, parsedData }: DetailsProps) {
  if (type === "task") return <TaskDetails parsedData={parsedData} />;
  return <GenericDetails parsedData={parsedData} />;
}

function TaskDetails({ parsedData }: { parsedData: Record<string, unknown> }) {
  const priority = parsedData["priority"];
  const estimate = parsedData["estimated_minutes"];
  const level = parsedData["effort_level"];
  const category = parsedData["effort_category"];
  const dueDate = parsedData["due_date"];
  const scheduledDate = parsedData["scheduled_date"];
  const scheduledTime = parsedData["scheduled_time"];
  const reasoning = parsedData["ai_reasoning"];

  const effortDisplay =
    level && category ? `${String(level)} · ${String(category)}` : "—";
  const estimateDisplay =
    typeof estimate === "number" ? `~${estimate}m` : "—";
  const priorityDisplay =
    typeof priority === "number" ? `P${priority}` : "—";
  const scheduledDisplay = scheduledDate
    ? scheduledTime
      ? `${String(scheduledDate)} ${String(scheduledTime)}`
      : String(scheduledDate)
    : "—";

  return (
    <>
      <div className="grid grid-cols-2 gap-3 text-xs">
        <Field label="Priority" value={priorityDisplay} />
        <Field label="Estimate" value={estimateDisplay} />
        <Field label="Effort" value={effortDisplay} />
        <Field label="Due date" value={dueDate ? String(dueDate) : "—"} />
        <Field label="Scheduled" value={scheduledDisplay} />
      </div>
      {typeof reasoning === "string" && reasoning.length > 0 && (
        <div className="mt-3">
          <span className="text-[10px] uppercase tracking-wider text-text-dim block mb-1">
            AI Reasoning
          </span>
          <p className="text-xs text-text-secondary italic">{reasoning}</p>
        </div>
      )}
    </>
  );
}

function GenericDetails({
  parsedData,
}: {
  parsedData: Record<string, unknown>;
}) {
  const entries = Object.entries(parsedData);
  if (entries.length === 0) {
    return <p className="text-xs italic text-text-dim">No details.</p>;
  }
  return (
    <div className="grid grid-cols-2 gap-3 text-xs">
      {entries.map(([k, v]) => (
        <Field key={k} label={humanizeKey(k)} value={formatValue(v)} />
      ))}
    </div>
  );
}

function Field({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <span className="text-text-dim block mb-1">{label}</span>
      <span className="text-text-primary">{value}</span>
    </div>
  );
}
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `cd frontend && npm test -- --run src/__tests__/BellCard.test.tsx`
Expected: PASS (6 tests total).

- [ ] **Step 5: Type-check**

Run: `cd frontend && npx tsc --noEmit`
Expected: no type errors.

- [ ] **Step 6: Manual smoke test**

Start the dev server in one terminal:

```bash
make dev
```

Open http://localhost:5173, trigger suggestions via a journal entry (or use existing pending suggestions). Click the bell → click a suggestion's metadata row → details appear. Click again → collapse. Click Approve → expansion is not triggered and the suggestion disappears. Close the dropdown → reopen → no card is expanded.

If no suggestions are available, you can temporarily stub by running `pytest backend/tests -k suggestion -s` logs to confirm backend wiring, but the UI smoke with real data is the goal.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/components/BellCard.tsx frontend/src/__tests__/BellCard.test.tsx
git commit -m "feat(bell): render parsed details inside expanded suggestion"
```

---

## Task 3: Full test sweep

**Files:**
- None (verification only)

- [ ] **Step 1: Run all frontend tests**

Run: `cd frontend && npm test -- --run`
Expected: PASS for all existing tests plus the new BellCard tests.

- [ ] **Step 2: Run lint/format**

Run: `make lint`
Expected: no new violations.

- [ ] **Step 3: (If violations) auto-fix and re-run**

Run: `make format && make lint`
Expected: clean.

- [ ] **Step 4: Commit lint fixes if any**

```bash
git add -u
git commit -m "chore: format"
```

(Skip this step if there are no changes.)

---

## Done

The notification bar now shows parsed details on click, without leaving the dropdown or touching the backend. `BellDropdown` manages which card is open; `BellCard` renders the toggle and dispatches presentation via `SuggestionDetails`. New tests cover the toggle, button isolation, task grid, missing fields, and generic fallback.
