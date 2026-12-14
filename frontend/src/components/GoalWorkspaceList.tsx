import { useMemo } from "react";
import type { GoalCommitment, GoalResponse } from "../types/goals";
import { goalTree } from "../lib/goalTree";
import { Button, GoalRow } from "../ui";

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
        <GoalRow
          testId={`goal-row-${goal.id}`}
          name={goal.name}
          selected={selected}
          onOpen={() => onSelect(goal.id)}
          status={goal.status}
          hideActiveStatus
          lifeArea={goal.life_area}
          summary={summary}
        />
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
