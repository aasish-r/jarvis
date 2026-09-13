import { useState } from "react";
import { Button } from "../ui";
import type { ViewComponentAction } from "./registry";
import { useViewActions } from "./ViewActionsContext";
import type { TaskListViewItem } from "./TaskListView";

export type { TaskListViewItem };

function humanize(value: string): string {
  return value.replace(/_/g, " ");
}

/** The inline actions a summary row may render, in display order. */
const INLINE_ACTIONS = ["complete", "defer", "skip", "delete"] as const;
type InlineActionId = (typeof INLINE_ACTIONS)[number];

const ACTION_LABELS: Record<InlineActionId, string> = {
  complete: "Complete",
  defer: "Defer",
  skip: "Skip",
  delete: "Delete",
};

/**
 * A list of task summaries shared by the list, backlog, and today View
 * Components. Presentational except for inline writes: each row renders the
 * subset of the owning View Component's registry allowlist that is single-step
 * and low-risk, invoking it through the Conversation's trust-spine actions.
 */
export function TaskSummaryList({
  tasks,
  emptyLabel = "No tasks to show.",
  componentId,
  actions,
  onActionComplete,
  onOpenDetail,
  testId = "task-summary-list",
}: {
  tasks: TaskListViewItem[];
  emptyLabel?: string;
  componentId?: string;
  actions?: Record<string, ViewComponentAction>;
  /** Called after an inline write resolves so a Workspace can refetch. */
  onActionComplete?: () => void;
  /** Workspace-only affordance to open the heavy detail editor. */
  onOpenDetail?: (task: TaskListViewItem) => void;
  testId?: string;
}) {
  const viewActions = useViewActions();
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [handled, setHandled] = useState<
    Record<string, "complete" | "skip" | "defer" | "pending" | "delete">
  >({});

  const canInvoke = Boolean(componentId && viewActions);
  const available = canInvoke
    ? INLINE_ACTIONS.filter((id) => actions?.[id])
    : [];

  async function invoke(actionId: InlineActionId, taskId: string) {
    if (!viewActions || !componentId) return;
    setBusyKey(`${actionId}:${taskId}`);
    try {
      const result = await viewActions.invokeAction(componentId, actionId, {
        task_id: taskId,
      });
      setHandled((prev) => ({
        ...prev,
        [taskId]: result.status === "pending" ? "pending" : actionId,
      }));
      onActionComplete?.();
    } finally {
      setBusyKey(null);
    }
  }

  if (tasks.length === 0) {
    return <p className="text-sm italic text-text-dim">{emptyLabel}</p>;
  }

  return (
    <ul className="space-y-2" data-testid={testId}>
      {tasks.map((task) => {
        const state = handled[task.id];
        const isDone =
          task.status === "done" || state === "complete" || state === "skip";
        return (
          <li
            key={task.id}
            className="rounded-md border border-border-subtle bg-bg-card px-3 py-2 shadow-sm"
          >
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                {onOpenDetail ? (
                  <button
                    type="button"
                    onClick={() => onOpenDetail(task)}
                    className="text-left text-sm text-text-primary hover:text-accent-gold"
                  >
                    {task.title}
                  </button>
                ) : (
                  <p className="text-sm text-text-primary">{task.title}</p>
                )}
                <div className="mt-1 flex flex-wrap items-center gap-2 text-label text-text-dim">
                  {state && state !== "pending" && state !== "delete" && (
                    <span className="rounded-pill bg-bg-chip px-2 py-0.5">
                      {state === "complete" ? "done" : state}
                    </span>
                  )}
                  {task.status && !state && (
                    <span className="rounded-pill bg-bg-chip px-2 py-0.5">
                      {humanize(task.status)}
                    </span>
                  )}
                  {task.life_area && (
                    <span className="rounded-pill bg-bg-chip px-2 py-0.5">
                      {task.life_area}
                    </span>
                  )}
                  {typeof task.priority === "number" && (
                    <span>P{task.priority}</span>
                  )}
                  {task.scheduled_date && (
                    <span>Scheduled {task.scheduled_date}</span>
                  )}
                  {task.due_date && <span>Due {task.due_date}</span>}
                </div>
              </div>
              {available.length > 0 && state !== "pending" && state !== "delete" && (
                <div className="flex shrink-0 items-center gap-1">
                  {available.map((actionId) => {
                    const action = actions?.[actionId];
                    if (!action) return null;
                    const disabled =
                      (actionId === "complete" || actionId === "skip") && isDone;
                    return (
                      <Button
                        key={actionId}
                        variant="ghost"
                        size="sm"
                        data-testid={`task-action-${actionId}-${task.id}`}
                        disabled={disabled}
                        loading={busyKey === `${actionId}:${task.id}`}
                        onClick={() => void invoke(actionId, task.id)}
                      >
                        {state === actionId
                          ? actionId === "complete"
                            ? "Done"
                            : ACTION_LABELS[actionId]
                          : action.label}
                      </Button>
                    );
                  })}
                </div>
              )}
            </div>
            {state === "pending" && (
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
