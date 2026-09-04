# Goal Parent Linking in Edit Form — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Allow users to set or change a parent goal when editing an existing goal via the GoalCard edit form.

**Architecture:** Frontend-only change. The backend already supports `parent_goal_id` in `GoalUpdate` with cycle detection. We add a dropdown to the `GoalEditForm` that shows eligible parent goals (any active goal excluding self and descendants), pass the full goals list down from the page, and send the selected parent through the existing `onSave` callback.

**Tech Stack:** React, TypeScript, existing goal API types

---

### Task 1: Add `allGoals` prop to `GoalCard` and parent dropdown to `GoalEditForm`

**Files:**
- Modify: `frontend/src/components/GoalCard.tsx`

- [ ] **Step 1: Add `allGoals` to both Props and EditFormProps interfaces**

At the top of `GoalCard.tsx`, update the interfaces to include the new prop:

```typescript
interface Props {
  goal: Goal;
  parentGoal?: Goal | null;
  allGoals: Goal[];
  isExpanded: boolean;
  onExpand: () => void;
  onCollapse: () => void;
  onSave: (patch: {
    name: string;
    description: string;
    why: string;
    life_area: "work" | "personal";
    parent_goal_id: string | null;
  }) => Promise<void>;
}

interface EditFormProps {
  goal: Goal;
  parentGoal?: Goal | null;
  allGoals: Goal[];
  onCollapse: () => void;
  onSave: (patch: {
    name: string;
    description: string;
    why: string;
    life_area: "work" | "personal";
    parent_goal_id: string | null;
  }) => Promise<void>;
}
```

- [ ] **Step 2: Add helper function to get descendant IDs**

Add this utility function above `GoalEditForm` (after the interfaces, before the component):

```typescript
function getDescendantIds(goalId: string, childrenByParentId: Map<string, Goal[]>): Set<string> {
  const ids = new Set<string>();
  const stack = childrenByParentId.get(goalId) ?? [];
  while (stack.length > 0) {
    const child = stack.pop()!;
    if (ids.has(child.id)) continue;
    ids.add(child.id);
    const grandchildren = childrenByParentId.get(child.id);
    if (grandchildren) stack.push(...grandchildren);
  }
  return ids;
}
```

- [ ] **Step 3: Update `GoalEditForm` to include parent goal selector**

Replace the entire `GoalEditForm` function with:

```typescript
function GoalEditForm({ goal, parentGoal, allGoals, onCollapse, onSave }: EditFormProps) {
  const [name, setName] = useState(goal.name);
  const [description, setDescription] = useState(goal.description ?? "");
  const [why, setWhy] = useState(goal.why);
  const [parentGoalId, setParentGoalId] = useState<string | null>(
    goal.parent_goal_id ?? null,
  );

  const lifeArea = goal.life_area ?? "personal";

  // Build eligible parent list: any active goal except self and descendants
  const childrenByParentId = new Map<string, Goal[]>();
  for (const g of allGoals) {
    const pid = g.parent_goal_id;
    if (pid) {
      const children = childrenByParentId.get(pid) ?? [];
      children.push(g);
      childrenByParentId.set(pid, children);
    }
  }
  const descendantIds = getDescendantIds(goal.id, childrenByParentId);
  const eligibleParents = allGoals.filter(
    (g) => g.status === "active" && g.id !== goal.id && !descendantIds.has(g.id),
  );

  const selectedParentGoal = eligibleParents.find(
    (g) => g.id === parentGoalId,
  );
  const parentLifeArea = selectedParentGoal?.life_area ?? "personal";
  const isCrossArea = selectedParentGoal && parentLifeArea !== lifeArea;

  return (
    <div className="bg-bg-card border border-border-focus rounded-lg px-4 py-3.5">
      <div className="mb-3 flex items-start justify-between gap-3">
        <div className="min-w-0">
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            className="w-full bg-transparent font-serif text-sm font-medium text-text-primary focus:outline-none"
          />
          {parentGoalId && selectedParentGoal && (
            <p className="mt-1 text-[11px] text-text-dim">
              Sub-goal of {selectedParentGoal.name}
              {isCrossArea && (
                <>
                  {" "}
                  <span className="inline-flex items-center gap-1">
                    · parent area <LifeAreaChip lifeArea={parentLifeArea} />
                  </span>
                </>
              )}
            </p>
          )}
        </div>
        <LifeAreaChip lifeArea={lifeArea} />
      </div>
      <textarea
        value={description}
        onChange={(e) => setDescription(e.target.value)}
        placeholder="Description"
        rows={2}
        className="w-full bg-transparent text-xs text-text-secondary mt-2 resize-none focus:outline-none"
      />
      <textarea
        value={why}
        onChange={(e) => setWhy(e.target.value)}
        placeholder="Why does this matter?"
        rows={2}
        className="w-full bg-transparent text-xs italic text-text-muted leading-relaxed placeholder:text-text-dim placeholder:italic mt-2 border-t border-border-subtle pt-2 resize-none focus:outline-none"
      />
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <label className="block text-[10px] font-medium uppercase tracking-wider text-text-dim">
          Life area
          <select
            aria-label="Life area"
            value={lifeArea}
            className="mt-1 w-full rounded border border-border-default bg-bg-page px-2 py-1.5 text-[12px] text-text-primary outline-none focus:border-accent-gold"
            disabled
          >
            <option value="personal">Personal</option>
            <option value="work">Work</option>
          </select>
        </label>
        <label className="block text-[10px] font-medium uppercase tracking-wider text-text-dim">
          Parent goal
          <select
            aria-label="Parent goal"
            value={parentGoalId ?? ""}
            onChange={(e) => setParentGoalId(e.target.value || null)}
            className="mt-1 w-full rounded border border-border-default bg-bg-page px-2 py-1.5 text-[12px] text-text-primary outline-none focus:border-accent-gold"
          >
            <option value="">None</option>
            {eligibleParents.map((g) => (
              <option key={g.id} value={g.id}>
                {g.name}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="flex items-center gap-2 mt-2">
        <button
          onClick={async () => {
            if (!name.trim()) return;
            await onSave({
              name: name.trim(),
              description: description.trim(),
              why: why.trim(),
              life_area: lifeArea,
              parent_goal_id: parentGoalId,
            });
          }}
          disabled={!name.trim()}
          className="px-3 py-1.5 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md hover:bg-bg-button-primary-hover disabled:opacity-50"
        >
          Save
        </button>
        <button
          onClick={onCollapse}
          className="px-3 py-1.5 text-xs text-text-muted hover:text-text-primary"
        >
          Cancel
        </button>
      </div>
    </div>
  );
}
```

Key changes from the original:
- Added `parentGoalId` local state initialized from `goal.parent_goal_id`
- Added `getDescendantIds` usage to exclude self + descendants from the dropdown
- Added a two-column grid with life area (disabled, display-only) and parent goal dropdown matching `CreateGoalForm` styling
- "Sub-goal of" label now reads from `selectedParentGoal` (the dropdown selection) instead of the `parentGoal` prop
- `onSave` sends `parent_goal_id: parentGoalId` (the local state) instead of `parentGoal?.id ?? null`

- [ ] **Step 4: Update `GoalCard` to accept and forward `allGoals`**

Update the `GoalCard` function to destructure `allGoals` and pass it to `GoalEditForm`:

```typescript
export function GoalCard({
  goal,
  parentGoal = null,
  allGoals,
  isExpanded,
  onExpand,
  onCollapse,
  onSave,
}: Props) {
```

And in the `isExpanded` branch, pass it through:

```typescript
if (isExpanded) {
  return (
    <GoalEditForm
      key={goal.id}
      goal={goal}
      parentGoal={parentGoal}
      allGoals={allGoals}
      onCollapse={onCollapse}
      onSave={onSave}
    />
  );
}
```

- [ ] **Step 5: Verify no lint errors**

Run: `cd frontend && npm run lint`
Expected: No errors in `GoalCard.tsx`

---

### Task 2: Pass `allGoals` from `Goals.tsx` to `GoalCard`

**Files:**
- Modify: `frontend/src/pages/Goals.tsx`

- [ ] **Step 1: Add `allGoals` prop to both `GoalCard` usages in `Goals.tsx`**

In the `renderGoalThread` function, add the `allGoals` prop to the `GoalCard` component:

```typescript
function renderGoalThread(goal: Goal, parentGoal: Goal | null = null) {
  return (
    <div
      key={goal.id}
      className={
        parentGoal
          ? "group relative ml-4 border-l border-border-subtle pl-3"
          : "group relative"
      }
    >
      <GoalCard
        goal={goal}
        parentGoal={parentGoal}
        allGoals={goals}
        isExpanded={expandedGoalId === goal.id}
        onExpand={() => setExpandedGoalId(goal.id)}
        onCollapse={() => setExpandedGoalId(null)}
        onSave={async (patch) => {
          await updateGoal(goal.id, patch);
          setExpandedGoalId(null);
          refresh();
        }}
      />
      {/* rest unchanged */}
```

- [ ] **Step 2: Verify no lint errors**

Run: `cd frontend && npm run lint`
Expected: No errors in `Goals.tsx`

- [ ] **Step 3: Commit**

```bash
git add frontend/src/components/GoalCard.tsx frontend/src/pages/Goals.tsx
git commit -m "feat: allow setting/changing parent goal from GoalCard edit form"
```

---

### Task 3: Manual verification

- [ ] **Step 1: Start the dev server and test the feature**

Run: `cd frontend && npm run dev`

Verify:
1. Open the Goals page
2. Expand an existing goal (click the card)
3. Confirm a "Parent goal" dropdown appears in the edit form
4. Confirm the dropdown shows "None" plus all active goals except the current one and its descendants
5. Select a parent goal, click Save — confirm the goal now appears nested under the parent
6. Expand the same goal again — confirm the selected parent is pre-populated in the dropdown
7. Change to "None", click Save — confirm the goal moves back to top-level
8. Try selecting a goal that is a descendant — confirm it's not in the dropdown

- [ ] **Step 2: Run full lint check**

Run: `cd frontend && npm run lint`
Expected: No errors
