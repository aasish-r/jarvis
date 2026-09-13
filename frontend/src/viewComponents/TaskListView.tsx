import { useState } from "react";
import { Button } from "../ui";
import type { ViewComponentProps } from "./registry";
import { useViewActions } from "./ViewActionsContext";

export interface TaskListViewItem {
  id: string;
  title: string;
  status?: string;
  priority?: number;
  life_area?: string;
  due_date?: string | null;
  scheduled_date?: string | null;
  estimated_minutes?: number | null;
}

export interface TaskListViewPayload extends Record<string, unknown> {
  tasks: TaskListViewItem[];
}

function humanize(value: string): string {
  return value.replace(/_/g, " ");
}

export function TaskListView({
  payload,
  componentId,
  actions,
}: ViewComponentProps<TaskListViewPayload>) {
  const viewActions = useViewActions();
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [handled, setHandled] = useState<Record<string, "done" | "pending">>(
    {},
  );
  const tasks = payload.tasks ?? [];
  const complete = componentId && viewActions ? actions?.complete : undefined;
  const remove = componentId && viewActions ? actions?.delete : undefined;

  async function invoke(actionId: string, taskId: string) {
    if (!viewActions || !componentId) return;
    setBusyKey(`${actionId}:${taskId}`);
    try {
      const result = await viewActions.invokeAction(componentId, actionId, {
        task_id: taskId,
      });
      setHandled((prev) => ({
        ...prev,
        [taskId]: result.status === "pending" ? "pending" : "done",
      }));
    } finally {
      setBusyKey(null);
    }
  }

  if (tasks.length === 0) {
    return <p className="text-sm italic text-text-dim">No tasks to show.</p>;
  }
  return (
    <ul className="space-y-2" data-testid="tasks-list-view">
      {tasks.map((task) => (
        <li
          key={task.id}
          className="rounded-md border border-border-subtle bg-bg-card px-3 py-2 shadow-sm"
        >
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <p className="text-sm text-text-primary">{task.title}</p>
              <div className="mt-1 flex flex-wrap items-center gap-2 text-label text-text-dim">
                {task.status && (
                  <span className="rounded-pill bg-bg-chip px-2 py-0.5">
                    {humanize(task.status)}
                  </span>
                )}
                {task.life_area && (
                  <span className="rounded-pill bg-bg-chip px-2 py-0.5">
                    {task.life_area}
                  </span>
                )}
                {typeof task.priority === "number" && <span>P{task.priority}</span>}
                {task.scheduled_date && <span>Scheduled {task.scheduled_date}</span>}
                {task.due_date && <span>Due {task.due_date}</span>}
              </div>
            </div>
            {(complete || remove) && (
              <div className="flex shrink-0 items-center gap-1">
                {remove && handled[task.id] !== "pending" && (
                  <Button
                    variant="ghost"
                    size="sm"
                    data-testid={`task-action-delete-${task.id}`}
                    loading={busyKey === `delete:${task.id}`}
                    onClick={() => void invoke("delete", task.id)}
                  >
                    {remove.label}
                  </Button>
                )}
                {complete && (
                  <Button
                    variant="ghost"
                    size="sm"
                    data-testid={`task-action-complete-${task.id}`}
                    disabled={handled[task.id] === "done"}
                    loading={busyKey === `complete:${task.id}`}
                    onClick={() => void invoke("complete", task.id)}
                  >
                    {handled[task.id] === "done" ? "Done" : complete.label}
                  </Button>
                )}
              </div>
            )}
          </div>
          {handled[task.id] === "pending" && (
            <p className="mt-1 text-label text-text-dim">Confirm in the panel.</p>
          )}
        </li>
      ))}
    </ul>
  );
}
