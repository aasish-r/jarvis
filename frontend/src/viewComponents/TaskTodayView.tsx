import type { ViewComponentProps } from "./registry";
import { TaskSummaryList, type TaskListViewItem } from "./TaskSummaryList";

export interface TaskTodayPayload extends Record<string, unknown> {
  date?: string;
  tasks: TaskListViewItem[];
}

interface TaskTodayViewProps extends ViewComponentProps<TaskTodayPayload> {
  /** Workspace-only affordance to open the heavy detail editor. */
  onOpenDetail?: (task: TaskListViewItem) => void;
  /** Called after an inline action resolves so a Workspace can refetch. */
  onActionComplete?: () => void;
}

/** The tasks scheduled for the user's current day. */
export function TaskTodayView({
  payload,
  componentId,
  actions,
  onOpenDetail,
  onActionComplete,
}: TaskTodayViewProps) {
  return (
    <div data-testid="tasks-today-view">
      {payload.date && (
        <p className="mb-3 text-label uppercase tracking-label text-text-dim">
          {payload.date}
        </p>
      )}
      <TaskSummaryList
        tasks={payload.tasks ?? []}
        emptyLabel="Nothing scheduled for today."
        componentId={componentId}
        actions={actions}
        onOpenDetail={onOpenDetail}
        onActionComplete={onActionComplete}
      />
    </div>
  );
}
