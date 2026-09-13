import { useState } from "react";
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
}: GoalListViewProps) {
  const viewActions = useViewActions();
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [statusById, setStatusById] = useState<Record<string, string>>({});
  const [pendingById, setPendingById] = useState<Record<string, boolean>>({});
  const goals = payload.goals ?? [];
  const canInvoke = Boolean(componentId && viewActions);
  const statusAction = canInvoke ? actions?.status : undefined;
  const deleteAction = canInvoke ? actions?.delete : undefined;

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
  return (
    <ul className="space-y-2" data-testid="goals-list-view">
      {goals.map((goal) => {
        const progress = progressLabel(goal);
        const status = statusById[goal.id] ?? goal.status;
        const nextStatus = toggledStatus(status);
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
                  {goal.deadline && (
                    <span>Target {formatDate(goal.deadline)}</span>
                  )}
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
              <p className="mt-1 text-label text-text-dim">
                Confirm in the panel.
              </p>
            )}
          </li>
        );
      })}
    </ul>
  );
}
