import type { ViewComponentProps } from "./registry";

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

export function TaskListView({ payload }: ViewComponentProps<TaskListViewPayload>) {
  const tasks = payload.tasks ?? [];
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
          <p className="text-sm text-text-primary">{task.title}</p>
          <div className="mt-1 flex flex-wrap items-center gap-2 text-[11px] text-text-dim">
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
