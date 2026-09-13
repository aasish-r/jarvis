import type { ViewComponentProps } from "./registry";
import { TaskSummaryList } from "./TaskSummaryList";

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

interface TaskListViewProps extends ViewComponentProps<TaskListViewPayload> {
  /**
   * Workspace-only affordance for the heavy detail editor. The Pane host does
   * not provide it, so inline actions stay single-step there.
   */
  onOpenDetail?: (task: TaskListViewItem) => void;
  /** Called after an inline action resolves so a Workspace can refetch. */
  onActionComplete?: () => void;
}

export function TaskListView({
  payload,
  componentId,
  actions,
  onOpenDetail,
  onActionComplete,
}: TaskListViewProps) {
  return (
    <TaskSummaryList
      tasks={payload.tasks ?? []}
      emptyLabel="No tasks to show."
      componentId={componentId}
      actions={actions}
      onOpenDetail={onOpenDetail}
      onActionComplete={onActionComplete}
      testId="tasks-list-view"
    />
  );
}
