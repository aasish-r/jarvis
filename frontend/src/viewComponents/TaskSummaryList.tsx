import type { TaskListViewItem } from "./TaskListView";

export type { TaskListViewItem };

function humanize(value: string): string {
  return value.replace(/_/g, " ");
}

/**
 * A read-only list of task summaries shared by the list, backlog, and today
 * View Components. Presentational only — interactive actions are declared by
 * the owning View Component's registry allowlist.
 */
export function TaskSummaryList({
  tasks,
  emptyLabel = "No tasks to show.",
}: {
  tasks: TaskListViewItem[];
  emptyLabel?: string;
}) {
  if (tasks.length === 0) {
    return <p className="text-sm italic text-text-dim">{emptyLabel}</p>;
  }
  return (
    <ul className="space-y-2" data-testid="task-summary-list">
      {tasks.map((task) => (
        <li
          key={task.id}
          className="rounded-md border border-border-subtle bg-bg-card px-3 py-2 shadow-sm"
        >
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
        </li>
      ))}
    </ul>
  );
}
