import { useCallback } from "react";
import { useBoardTasks } from "../hooks/useBoardTasks";
import type { BoardStatus, BoardTasks, Task } from "../types/api";
import { BoardCard } from "./BoardCard";
import { BoardColumn } from "./BoardColumn";

interface Props {
  onOpenDetail: (task: Task) => void;
  refreshKey?: number;
}

const COLUMN_ORDER: { status: BoardStatus; label: string }[] = [
  { status: "pending_review", label: "Pending review" },
  { status: "confirmed", label: "Backlog" },
  { status: "scheduled", label: "Scheduled" },
  { status: "in_progress", label: "In progress" },
  { status: "done", label: "Done" },
  { status: "skipped", label: "Skipped" },
];

function todayIso(): string {
  return new Date().toISOString().slice(0, 10);
}

// Column-local sort functions. Kept per-column so Phase 6 can swap in
// AI-driven ordering for a single column without touching the board shell.
function sortFor(status: BoardStatus, tasks: Task[]): Task[] {
  const today = todayIso();
  switch (status) {
    case "pending_review":
    case "confirmed":
      return [...tasks].sort(
        (a, b) =>
          a.priority - b.priority ||
          b.created_at.localeCompare(a.created_at),
      );
    case "scheduled": {
      const overdue: Task[] = [];
      const upcoming: Task[] = [];
      for (const t of tasks) {
        if (t.scheduled_date && t.scheduled_date < today) overdue.push(t);
        else upcoming.push(t);
      }
      overdue.sort((a, b) =>
        (a.scheduled_date ?? "").localeCompare(b.scheduled_date ?? ""),
      );
      upcoming.sort((a, b) => {
        const byDate = (a.scheduled_date ?? "").localeCompare(b.scheduled_date ?? "");
        if (byDate !== 0) return byDate;
        return (a.scheduled_time ?? "").localeCompare(b.scheduled_time ?? "");
      });
      return [...overdue, ...upcoming];
    }
    case "in_progress":
      return [...tasks].sort((a, b) => b.updated_at.localeCompare(a.updated_at));
    case "done":
      return [...tasks].sort((a, b) =>
        (b.completed_at ?? "").localeCompare(a.completed_at ?? ""),
      );
    case "skipped":
      return [...tasks].sort((a, b) => b.updated_at.localeCompare(a.updated_at));
  }
}

function overdueCountFor(tasks: Task[]): number {
  const today = todayIso();
  return tasks.filter((t) => t.scheduled_date && t.scheduled_date < today).length;
}

export function TaskBoard({ onOpenDetail }: Props) {
  const { board, loading } = useBoardTasks();

  const renderColumn = useCallback(
    (status: BoardStatus, label: string, items: Task[]) => {
      const sorted = sortFor(status, items);
      const overdue = status === "scheduled" ? overdueCountFor(items) : 0;

      return (
        <BoardColumn
          key={status}
          status={status}
          label={label}
          count={items.length}
          overdueCount={overdue}
        >
          {sorted.map((task, i) => {
            const showDivider =
              status === "scheduled" &&
              overdue > 0 &&
              i === overdue;
            return (
              <div key={task.id}>
                {showDivider && (
                  <hr className="border-border-subtle my-1.5" aria-label="overdue divider" />
                )}
                <BoardCard task={task} column={status} onOpen={onOpenDetail} />
              </div>
            );
          })}
        </BoardColumn>
      );
    },
    [onOpenDetail],
  );

  if (loading) {
    return <p className="text-text-dim text-sm italic">Loading board…</p>;
  }

  return (
    <div className="flex gap-3 overflow-x-auto pb-2">
      {COLUMN_ORDER.map(({ status, label }) =>
        renderColumn(status, label, board[status as keyof BoardTasks]),
      )}
    </div>
  );
}
