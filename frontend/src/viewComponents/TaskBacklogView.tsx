import type { ViewComponentProps } from "./registry";
import { TaskSummaryList, type TaskListViewItem } from "./TaskSummaryList";

export interface TaskBacklogPayload extends Record<string, unknown> {
  tasks: TaskListViewItem[];
}

/** The backlog: unscheduled and overdue tasks waiting to be planned. */
export function TaskBacklogView({
  payload,
}: ViewComponentProps<TaskBacklogPayload>) {
  return (
    <div data-testid="tasks-backlog-view">
      <TaskSummaryList
        tasks={payload.tasks ?? []}
        emptyLabel="No backlog — nice."
      />
    </div>
  );
}
