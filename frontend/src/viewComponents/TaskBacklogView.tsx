import type { ViewComponentProps } from "./registry";
import { TaskSummaryList, type TaskListViewItem } from "./TaskSummaryList";

export interface TaskBacklogPayload extends Record<string, unknown> {
  tasks: TaskListViewItem[];
}

interface TaskBacklogViewProps
  extends ViewComponentProps<TaskBacklogPayload> {
  /** Workspace-only affordance to open the heavy detail editor. */
  onOpenDetail?: (task: TaskListViewItem) => void;
  /** Called after an inline action resolves so a Workspace can refetch. */
  onActionComplete?: () => void;
}

/** The backlog: unscheduled and overdue tasks waiting to be planned. */
export function TaskBacklogView({
  payload,
  componentId,
  actions,
  onOpenDetail,
  onActionComplete,
}: TaskBacklogViewProps) {
  return (
    <div data-testid="tasks-backlog-view">
      <TaskSummaryList
        tasks={payload.tasks ?? []}
        emptyLabel="No backlog — nice."
        componentId={componentId}
        actions={actions}
        onOpenDetail={onOpenDetail}
        onActionComplete={onActionComplete}
      />
    </div>
  );
}
