import type { ViewComponentProps } from "./registry";
import { TaskSummaryList, type TaskListViewItem } from "./TaskSummaryList";

export interface TaskTodayPayload extends Record<string, unknown> {
  date?: string;
  tasks: TaskListViewItem[];
}

/** The tasks scheduled for the user's current day. */
export function TaskTodayView({
  payload,
}: ViewComponentProps<TaskTodayPayload>) {
  return (
    <div data-testid="tasks-today-view">
      {payload.date && (
        <p className="mb-3 text-[11px] uppercase tracking-[0.1em] text-text-dim">
          {payload.date}
        </p>
      )}
      <TaskSummaryList
        tasks={payload.tasks ?? []}
        emptyLabel="Nothing scheduled for today."
      />
    </div>
  );
}
