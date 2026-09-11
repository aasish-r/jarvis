import type { ViewComponentProps } from "./registry";
import { TaskSummaryList, type TaskListViewItem } from "./TaskSummaryList";

export interface TaskBoardPayload extends Record<string, unknown> {
  board: Record<string, TaskListViewItem[]>;
}

const COLUMNS: { key: string; label: string }[] = [
  { key: "pending_review", label: "Pending review" },
  { key: "confirmed", label: "Backlog" },
  { key: "scheduled", label: "Scheduled" },
  { key: "in_progress", label: "In progress" },
  { key: "done", label: "Done" },
  { key: "skipped", label: "Skipped" },
];

/** The task board: status columns, each rendering its tasks from real data. */
export function TaskBoardView({
  payload,
}: ViewComponentProps<TaskBoardPayload>) {
  const board = payload.board ?? {};
  const columns = COLUMNS.filter((column) => board[column.key] !== undefined);

  return (
    <div className="space-y-5" data-testid="tasks-board-view">
      {columns.map((column) => {
        const tasks = board[column.key] ?? [];
        return (
          <section key={column.key}>
            <div className="mb-2 flex items-center justify-between">
              <h3 className="text-[11px] uppercase tracking-[0.1em] text-text-dim">
                {column.label}
              </h3>
              <span className="text-[11px] text-text-dim">{tasks.length}</span>
            </div>
            <TaskSummaryList
              tasks={tasks}
              emptyLabel={`Nothing in ${column.label.toLowerCase()}.`}
            />
          </section>
        );
      })}
    </div>
  );
}
