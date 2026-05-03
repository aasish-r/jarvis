import type { BoardStatus, Task } from "../types/api";

interface Props {
  task: Task;
  column: BoardStatus;
  onOpen: (task: Task) => void;
}

function formatDate(iso: string): string {
  const d = new Date(iso + "T00:00:00");
  return d.toLocaleDateString("en-US", { month: "short", day: "numeric" });
}

export function BoardCard({ task, column, onOpen }: Props) {
  const today = new Date().toISOString().slice(0, 10);
  const isOverdue =
    column === "scheduled" &&
    task.scheduled_date !== null &&
    task.scheduled_date < today;

  const borderClass = isOverdue
    ? "border-l-2 border-l-accent-red"
    : task.priority <= 2
      ? "border-l-2 border-l-accent-red"
      : "";

  return (
    <button
      type="button"
      onClick={() => onOpen(task)}
      data-task-id={task.id}
      className={`w-full text-left bg-bg-card border border-border-default rounded-lg p-2.5 mb-2 hover:border-border-focus transition-colors ${borderClass}`}
    >
      <p className="text-[13px] leading-snug text-text-primary">{task.title}</p>

      <div className="flex flex-wrap gap-1.5 mt-1.5">
        <span className="text-[9px] uppercase tracking-wide px-1.5 py-0.5 rounded-lg bg-bg-chip text-text-muted">
          P{task.priority}
        </span>
        {task.estimated_minutes && (
          <span className="text-[9px] px-1.5 py-0.5 rounded-lg bg-bg-chip text-text-muted">
            ~{task.estimated_minutes}m
          </span>
        )}
        {task.goal_id && (
          <span className="text-[9px] px-1.5 py-0.5 rounded-lg bg-accent-gold-pale text-accent-gold">
            ↳ goal
          </span>
        )}
      </div>

      {column === "scheduled" && task.scheduled_date && (
        <p
          className={`text-[10px] mt-1.5 ${
            isOverdue ? "text-accent-red font-medium" : "text-text-dim"
          }`}
        >
          {isOverdue ? "Overdue · " : ""}
          {formatDate(task.scheduled_date)}
        </p>
      )}

      {task.due_date && column !== "scheduled" && (
        <p className="text-[10px] text-text-dim mt-1.5">
          due {formatDate(task.due_date)}
        </p>
      )}
    </button>
  );
}
