import { useMemo, useState } from "react";
import { Button } from "../ui";
import type { ViewComponentProps } from "./registry";
import { useViewActions } from "./ViewActionsContext";

export interface GoalListViewItem {
  id: string;
  name: string;
  description?: string;
  why?: string;
  category?: string;
  life_area?: string;
  parent_goal_id?: string | null;
  status?: string;
  current_value?: number;
  target_value?: number | null;
  target_unit?: string | null;
  deadline?: string | null;
}

export interface GoalListViewPayload extends Record<string, unknown> {
  goals: GoalListViewItem[];
}

interface GoalListViewProps extends ViewComponentProps<GoalListViewPayload> {
  /**
   * Workspace-only affordance for the heavy edit form. The Pane host does not
   * provide it, so inline actions stay single-step there.
   */
  onEdit?: (goal: GoalListViewItem) => void;
  /** Called after an inline action resolves so a Workspace can refetch. */
  onActionComplete?: () => void;
  /**
   * Workspace-only hierarchy. When true, child goals nest beneath their parent
   * (visibly indented by `parent_goal_id`). The Pane host omits this, so the
   * Pane keeps the flat list.
   */
  nested?: boolean;
}

function buildGoalTree(goals: GoalListViewItem[]) {
  const byId = new Set(goals.map((goal) => goal.id));
  const childrenByParentId = new Map<string, GoalListViewItem[]>();

  for (const goal of goals) {
    const parentId = goal.parent_goal_id;
    if (!parentId || !byId.has(parentId)) continue;
    const children = childrenByParentId.get(parentId) ?? [];
    children.push(goal);
    childrenByParentId.set(parentId, children);
  }

  const roots = goals.filter(
    (goal) => !goal.parent_goal_id || !byId.has(goal.parent_goal_id),
  );

  return { roots, childrenByParentId };
}

function formatDate(value: string): string {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleDateString("en-US", { month: "short", day: "numeric" });
}

function progressLabel(goal: GoalListViewItem): string | null {
  const { current_value, target_value, target_unit } = goal;
  if (typeof target_value !== "number") return null;
  const unit = target_unit ? ` ${target_unit}` : "";
  return `${current_value ?? 0} / ${target_value}${unit}`;
}

function toggledStatus(status: string | undefined): "active" | "inactive" {
  return status === "active" ? "inactive" : "active";
}

export function GoalListView({
  payload,
  componentId,
  actions,
  onEdit,
  onActionComplete,
  nested = false,
}: GoalListViewProps) {
  const viewActions = useViewActions();
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [statusById, setStatusById] = useState<Record<string, string>>({});
  const [pendingById, setPendingById] = useState<Record<string, boolean>>({});
  const goals = useMemo(() => payload.goals ?? [], [payload.goals]);
  const canInvoke = Boolean(componentId && viewActions);
  const statusAction = canInvoke ? actions?.status : undefined;
  const deleteAction = canInvoke ? actions?.delete : undefined;
  const { roots, childrenByParentId } = useMemo(
    () => buildGoalTree(goals),
    [goals],
  );

  async function invoke(
    actionId: string,
    goalId: string,
    params: Record<string, unknown>,
  ) {
    if (!viewActions || !componentId) return;
    setBusyKey(`${actionId}:${goalId}`);
    try {
      const result = await viewActions.invokeAction(
        componentId,
        actionId,
        params,
      );
      if (result.status === "pending") {
        setPendingById((prev) => ({ ...prev, [goalId]: true }));
      } else if (actionId === "status") {
        setStatusById((prev) => ({
          ...prev,
          [goalId]: String(params.status),
        }));
      }
      onActionComplete?.();
    } finally {
      setBusyKey(null);
    }
  }

  if (goals.length === 0) {
    return <p className="text-sm italic text-text-dim">No goals to show.</p>;
  }

  function renderGoal(goal: GoalListViewItem) {
    const progress = progressLabel(goal);
    const status = statusById[goal.id] ?? goal.status;
    const nextStatus = toggledStatus(status);
    const children = nested ? (childrenByParentId.get(goal.id) ?? []) : [];
    return (
      <li
        key={goal.id}
        className="rounded-md border border-border-subtle bg-bg-card px-3 py-2 shadow-sm"
      >
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="text-sm text-text-primary">{goal.name}</p>
            {goal.why && (
              <p className="mt-0.5 text-xs italic text-text-muted">
                — {goal.why}
              </p>
            )}
            <div className="mt-1 flex flex-wrap items-center gap-2 text-label text-text-dim">
              {status && (
                <span className="rounded-pill bg-bg-chip px-2 py-0.5">
                  {status.replace(/_/g, " ")}
                </span>
              )}
              {goal.life_area && (
                <span className="rounded-pill bg-bg-chip px-2 py-0.5">
                  {goal.life_area}
                </span>
              )}
              {progress && <span>{progress}</span>}
              {goal.deadline && <span>Target {formatDate(goal.deadline)}</span>}
            </div>
          </div>
          {(onEdit || statusAction || deleteAction) && (
            <div className="flex shrink-0 items-center gap-1">
              {onEdit && (
                <Button
                  variant="ghost"
                  size="sm"
                  data-testid={`goal-action-edit-${goal.id}`}
                  onClick={() => onEdit(goal)}
                >
                  Edit
                </Button>
              )}
              {statusAction && (
                <Button
                  variant="ghost"
                  size="sm"
                  data-testid={`goal-action-status-${goal.id}`}
                  loading={busyKey === `status:${goal.id}`}
                  onClick={() =>
                    void invoke("status", goal.id, {
                      goal_id: goal.id,
                      status: nextStatus,
                    })
                  }
                >
                  {nextStatus === "inactive" ? "Deactivate" : "Activate"}
                </Button>
              )}
              {deleteAction && !pendingById[goal.id] && (
                <Button
                  variant="ghost"
                  size="sm"
                  data-testid={`goal-action-delete-${goal.id}`}
                  loading={busyKey === `delete:${goal.id}`}
                  onClick={() =>
                    void invoke("delete", goal.id, { goal_id: goal.id })
                  }
                >
                  {deleteAction.label}
                </Button>
              )}
            </div>
          )}
        </div>
        {pendingById[goal.id] && (
          <p className="mt-1 text-label text-text-dim">Confirm in the panel.</p>
        )}
        {children.length > 0 && (
          <ul
            data-testid={`goal-children-${goal.id}`}
            className="mt-2 ml-4 space-y-2 border-l border-border-subtle pl-3"
          >
            {children.map(renderGoal)}
          </ul>
        )}
      </li>
    );
  }

  const rendered = nested ? roots : goals;
  return (
    <ul className="space-y-2" data-testid="goals-list-view">
      {rendered.map(renderGoal)}
    </ul>
  );
}
