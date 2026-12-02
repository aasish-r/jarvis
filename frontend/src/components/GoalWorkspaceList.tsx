import { useMemo } from "react";
import type { GoalCommitment, GoalResponse } from "../types/goals";
import { Button, Chip, LifeAreaChip, cn } from "../ui";

/** The REST list carries the additive commitments read (#263). */
export type WorkspaceGoal = GoalResponse & { commitments?: GoalCommitment[] };

interface Props {
  goals: WorkspaceGoal[];
  selectedId: string | null;
  onSelect: (goalId: string) => void;
  onNew: () => void;
  /** Hides the "+ New goal" link while the create form is open. */
  creating?: boolean;
}

/** Direct children by parent id; a goal whose parent is absent is a root. */
function goalTree(goals: WorkspaceGoal[]) {
  const ids = new Set(goals.map((goal) => goal.id));
  const childrenByParentId = new Map<string, WorkspaceGoal[]>();
  const roots: WorkspaceGoal[] = [];
  for (const goal of goals) {
    const parentId = goal.parent_goal_id;
    if (parentId && ids.has(parentId)) {
      const children = childrenByParentId.get(parentId) ?? [];
      children.push(goal);
      childrenByParentId.set(parentId, children);
    } else {
      roots.push(goal);
    }
  }
  return { roots, childrenByParentId };
}

/** The one quiet line a row carries: this week's habit completions, else the target. */
function goalSummaryLine(goal: WorkspaceGoal): string | null {
  const done = (goal.commitments ?? []).reduce(
    (sum, commitment) => sum + commitment.done_this_week,
    0,
  );
  if (done > 0) {
    return `${done} habit ${done === 1 ? "completion" : "completions"} this week`;
  }
  if (typeof goal.target_value === "number") {
    const unit = goal.unit ? ` ${goal.unit}` : "";
    return `${goal.current_value ?? 0} / ${goal.target_value}${unit}`;
  }
  return null;
}

export function GoalWorkspaceList({
  goals,
  selectedId,
  onSelect,
  onNew,
  creating = false,
}: Props) {
  const { roots, childrenByParentId } = useMemo(() => goalTree(goals), [goals]);

  function renderGoal(goal: WorkspaceGoal, seen: Set<string>) {
    if (seen.has(goal.id)) return null;
    const path = new Set(seen).add(goal.id);
    const children = childrenByParentId.get(goal.id) ?? [];
    const summary = goalSummaryLine(goal);
    const selected = goal.id === selectedId;
    return (
      <li key={goal.id}>
        <button
          type="button"
          data-testid={`goal-row-${goal.id}`}
          aria-current={selected ? "true" : undefined}
          onClick={() => onSelect(goal.id)}
          className={cn(
            "block w-full rounded-md border px-3 py-2 text-left",
            selected
              ? "border-accent-gold bg-bg-card shadow-sm"
              : "border-transparent hover:bg-bg-chip",
            goal.status !== "active" && "opacity-70",
          )}
        >
          <span className="flex items-center justify-between gap-2">
            <span className="min-w-0 truncate text-sm text-text-primary">
              {goal.name}
            </span>
            {goal.life_area && <LifeAreaChip lifeArea={goal.life_area} />}
          </span>
          {goal.status !== "active" && (
            <Chip size="sm" className="mt-1">
              {goal.status.replace(/_/g, " ")}
            </Chip>
          )}
          {summary && (
            <span className="mt-0.5 block truncate text-label text-text-dim">
              {summary}
            </span>
          )}
        </button>
        {children.length > 0 && (
          <ul
            data-testid={`goal-children-${goal.id}`}
            className="ml-4 mt-1 space-y-1 border-l border-border-subtle pl-2"
          >
            {children.map((child) => renderGoal(child, path))}
          </ul>
        )}
      </li>
    );
  }

  return (
    <nav aria-label="Goals" data-testid="goal-workspace-list">
      <ul className="space-y-1">
        {roots.map((goal) => renderGoal(goal, new Set()))}
      </ul>
      {!creating && (
        <Button variant="text" size="sm" className="mt-3" onClick={onNew}>
          + New goal
        </Button>
      )}
    </nav>
  );
}
