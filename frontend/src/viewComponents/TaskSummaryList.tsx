import { useState } from "react";
import { useViewActionInvoker } from "../hooks/useViewActionInvoker";
import { isTerminalStatus, taskStatusLabel } from "../lib/taskStatus";
import { Button, TaskRow } from "../ui";
import type { ViewComponentAction } from "./registry";
import { useViewActions } from "./ViewActionsContext";
import type { TaskListViewItem } from "./TaskListView";

export type { TaskListViewItem };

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
  const { run, busyKey, pendingById, resultFor } = useViewActionInvoker(
    componentId,
    actions,
  );
  // Which inline action last resolved for a row, for its success affordance.
  const [lastActionById, setLastActionById] = useState<
    Record<string, InlineActionId>
  >({});

  const canInvoke = Boolean(componentId && viewActions);
  const available = canInvoke
    ? INLINE_ACTIONS.filter((id) => actions?.[id])
    : [];

  function runAction(actionId: InlineActionId, taskId: string) {
    // One inline write through the shared lifecycle: the invoker owns the
    // allowlist guard, the single-flight busy key and the failure toast, so a
    // rejected row write can no longer fail silently.
    void run({
      actionId,
      itemId: taskId,
      params: { task_id: taskId },
      failureMessage: "Couldn't update that task. Try again.",
      onSuccess: () => {
        setLastActionById((prev) => ({ ...prev, [taskId]: actionId }));
        onActionComplete?.();
      },
    });
  }

  if (tasks.length === 0) {
    return <p className="text-sm italic text-text-dim">{emptyLabel}</p>;
  }

  return (
    <ul className="space-y-2" data-testid={testId}>
      {tasks.map((task) => {
        const appliedAction = resultFor(task.id)
          ? lastActionById[task.id]
          : undefined;
        const state = pendingById[task.id] ? "pending" : appliedAction;
        const isDone =
          isTerminalStatus(task.status) ||
          state === "complete" ||
          state === "skip";
        const showActions =
          available.length > 0 && state !== "pending" && state !== "delete";
        return (
          <TaskRow
            key={task.id}
            density="compact"
            testId="task-summary-row"
            title={task.title}
            hideToggle
            onTitleClick={onOpenDetail ? () => onOpenDetail(task) : undefined}
            className="rounded-md border-border-subtle bg-bg-card shadow-sm"
            meta={
              <div className="flex flex-wrap items-center gap-2">
                {state && state !== "pending" && state !== "delete" && (
                  <span className="rounded-pill bg-bg-chip px-2 py-0.5">
                    {state === "complete" ? "done" : state}
                  </span>
                )}
                {task.status && !state && (
                  <span className="rounded-pill bg-bg-chip px-2 py-0.5">
                    {taskStatusLabel(task.status)}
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
            }
            actions={
              showActions ? (
                <div className="flex shrink-0 items-center gap-1">
                  {available.map((actionId) => {
                    const action = actions?.[actionId];
                    if (!action) return null;
                    const disabled =
                      (actionId === "complete" || actionId === "skip") &&
                      isDone;
                    return (
                      <Button
                        key={actionId}
                        variant="ghost"
                        size="sm"
                        data-testid={`task-action-${actionId}-${task.id}`}
                        disabled={disabled}
                        loading={busyKey === `${actionId}:${task.id}`}
                        onClick={() => runAction(actionId, task.id)}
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
              ) : undefined
            }
            footer={
              state === "pending" ? (
                <p className="text-body-sm text-text-dim">
                  Confirm in the conversation.
                </p>
              ) : undefined
            }
          />
        );
      })}
    </ul>
  );
}
