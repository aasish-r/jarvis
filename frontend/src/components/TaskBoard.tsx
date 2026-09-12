import {
  DndContext,
  PointerSensor,
  useSensor,
  useSensors,
  type DragEndEvent,
} from "@dnd-kit/core";
import { arrayMove } from "@dnd-kit/sortable";
import { useCallback, useEffect, useState } from "react";
import { reorderTask, scheduleTask, skipTask, updateTask } from "../api/tasks";
import { todayLocalIso } from "../lib/dates";
import { tasksPageStore } from "../stores/tasksPageStore";
import type { BoardStatus, BoardTasks, TaskResponse } from "../types/tasks";
import { BoardCard } from "./BoardCard";
import { BoardColumn } from "./BoardColumn";
import { DatePickerPopover } from "./DatePickerPopover";
import { SkipReasonPopover } from "./SkipReasonPopover";

interface Props {
  board: BoardTasks;
  setBoard: (b: BoardTasks) => void;
  loading: boolean;
  refresh: () => Promise<void>;
  onOpenDetail: (task: TaskResponse) => void;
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
  return todayLocalIso();
}

function sortFor(status: BoardStatus, tasks: TaskResponse[]): TaskResponse[] {
  const today = todayIso();

  if (status === "scheduled") {
    const overdue: TaskResponse[] = [];
    const upcoming: TaskResponse[] = [];
    for (const t of tasks) {
      if (t.scheduled_date && t.scheduled_date < today) overdue.push(t);
      else upcoming.push(t);
    }
    const cmp = (a: TaskResponse, b: TaskResponse) =>
      a.priority - b.priority || a.sort_rank - b.sort_rank;
    overdue.sort(cmp);
    upcoming.sort(cmp);
    return [...overdue, ...upcoming];
  }

  return [...tasks].sort(
    (a, b) => a.priority - b.priority || a.sort_rank - b.sort_rank,
  );
}

function overdueCountFor(tasks: TaskResponse[]): number {
  const today = todayIso();
  return tasks.filter((t) => t.scheduled_date && t.scheduled_date < today)
    .length;
}

function isAllowedTransition(from: BoardStatus, to: BoardStatus): boolean {
  if (to === "pending_review") return false; // never a manual target
  if (from === "pending_review" && to !== "confirmed" && to !== "skipped") {
    return false;
  }
  return true;
}

// Locally move a task between buckets in the board state. Used for optimistic
// updates. Returns a new BoardTasks object.
function moveLocally(
  board: BoardTasks,
  taskId: string,
  from: BoardStatus,
  to: BoardStatus,
  patch: Partial<TaskResponse> = {},
): BoardTasks {
  const found = board[from].find((t) => t.id === taskId);
  if (!found) return board;
  const next: BoardTasks = {
    pending_review: [...board.pending_review],
    confirmed: [...board.confirmed],
    scheduled: [...board.scheduled],
    in_progress: [...board.in_progress],
    done: [...board.done],
    skipped: [...board.skipped],
  };
  next[from] = next[from].filter((t) => t.id !== taskId);
  next[to] = [{ ...found, ...patch, status: to }, ...next[to]];
  return next;
}

export function TaskBoard({
  board,
  setBoard,
  loading,
  refresh,
  onOpenDetail,
}: Props) {
  const [rejectedId, setRejectedId] = useState<string | null>(null);
  const [completingId, setCompletingId] = useState<string | null>(null);
  const [datePicker, setDatePicker] = useState<{
    task: TaskResponse;
    fromColumn: BoardStatus;
    x: number;
    y: number;
  } | null>(null);
  const [skipPopover, setSkipPopover] = useState<{
    task: TaskResponse;
    fromColumn: BoardStatus;
    x: number;
    y: number;
  } | null>(null);
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
  );

  const flashRejected = useCallback((taskId: string) => {
    setRejectedId(taskId);
    window.setTimeout(
      () => setRejectedId((id) => (id === taskId ? null : id)),
      600,
    );
  }, []);

  // Phase 6 Plan 03 / UI-SPEC I-03 / D-06: fade the source-column card before
  // the data refetch removes it. 200ms matches `motion-safe:duration-200` on
  // the BoardCard wrapper. Reduced-motion users see instant state changes
  // (the card simply unmounts on the next render with no visible fade).
  const flashCompleting = useCallback((taskId: string) => {
    setCompletingId(taskId);
    window.setTimeout(
      () => setCompletingId((id) => (id === taskId ? null : id)),
      200,
    );
  }, []);

  useEffect(() => {
    tasksPageStore.register({ flashCompleting });
    return () => {
      tasksPageStore.register({ flashCompleting: null });
    };
  }, [flashCompleting]);

  const renderColumn = useCallback(
    (status: BoardStatus, label: string, items: TaskResponse[]) => {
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
              status === "scheduled" && overdue > 0 && i === overdue;
            return (
              <div
                key={task.id}
                data-task-id={task.id}
                className={
                  rejectedId === task.id
                    ? "animate-pulse ring-1 ring-accent-red rounded-lg"
                    : ""
                }
              >
                {showDivider && (
                  <hr
                    className="border-border-subtle my-1.5"
                    aria-label="overdue divider"
                  />
                )}
                <BoardCard
                  task={task}
                  column={status}
                  onOpen={onOpenDetail}
                  completing={completingId === task.id}
                />
              </div>
            );
          })}
        </BoardColumn>
      );
    },
    [onOpenDetail, rejectedId, completingId],
  );

  async function handleDragEnd(event: DragEndEvent) {
    const over = event.over;
    const active = event.active;
    if (!over) return;

    const task = active.data.current?.task as TaskResponse | undefined;
    const fromColumn = active.data.current?.fromColumn as
      | BoardStatus
      | undefined;
    if (!task || !fromColumn) return;

    // Drop target may be a column (cross-column move) or another card (within-column reorder).
    const toColumnFromColumn = over.data.current?.columnStatus as
      | BoardStatus
      | undefined;
    const overTask = over.data.current?.task as TaskResponse | undefined;
    const overFromColumn = over.data.current?.fromColumn as
      | BoardStatus
      | undefined;

    // Within-column reorder: dropped on another card in the same column.
    if (overTask && overFromColumn === fromColumn && overTask.id !== task.id) {
      const before = board;
      const items = sortFor(fromColumn, board[fromColumn]);
      const fromIdx = items.findIndex((t) => t.id === task.id);
      const toIdx = items.findIndex((t) => t.id === overTask.id);
      if (fromIdx === -1 || toIdx === -1) return;
      const reordered = arrayMove(items, fromIdx, toIdx);

      // Determine API args: place the moved task next to the neighbor on the
      // appropriate side. If we moved the task UP, it now sits BEFORE overTask.
      // If we moved it DOWN, it sits AFTER overTask.
      const movedDown = toIdx > fromIdx;
      const reqArgs = movedDown
        ? { after_task_id: overTask.id }
        : { before_task_id: overTask.id };

      // Optimistic local sort_rank update — assign a rank that puts the moved
      // task in the new position. We don't try to compute the exact midpoint
      // client-side; we just update the array order. The next refresh
      // applies the canonical rank from the server.
      const optimisticBoard: BoardTasks = {
        ...board,
        [fromColumn]: reordered.map((t) => ({
          ...t,
          // Synthesize a strictly-increasing local rank only inside the
          // moving task's priority band so sortFor renders the new order.
          sort_rank:
            t.id === task.id
              ? overTask.sort_rank + (movedDown ? 1 : -1)
              : t.sort_rank,
          priority: t.id === task.id ? overTask.priority : t.priority,
        })),
      };
      setBoard(optimisticBoard);

      try {
        await reorderTask(task.id, reqArgs);
        await refresh();
      } catch {
        setBoard(before);
        flashRejected(task.id);
      }
      return;
    }

    // Cross-column drop (existing flow).
    const toColumn = toColumnFromColumn;
    if (!toColumn) return;
    if (fromColumn === toColumn) return;

    if (!isAllowedTransition(fromColumn, toColumn)) {
      flashRejected(task.id);
      return;
    }

    if (toColumn === "scheduled") {
      const rect = (event.active.rect.current.translated ??
        event.active.rect.current.initial) as {
        left: number;
        top: number;
      } | null;
      setDatePicker({
        task,
        fromColumn,
        x: rect?.left ?? window.innerWidth / 2,
        y: rect?.top ?? window.innerHeight / 2,
      });
      return;
    }

    if (toColumn === "skipped") {
      const rect = (event.active.rect.current.translated ??
        event.active.rect.current.initial) as {
        left: number;
        top: number;
      } | null;
      setSkipPopover({
        task,
        fromColumn,
        x: rect?.left ?? window.innerWidth / 2,
        y: rect?.top ?? window.innerHeight / 2,
      });
      return;
    }

    const patch: Partial<TaskResponse> = {};
    if (toColumn === "confirmed") {
      patch.scheduled_date = null;
      patch.scheduled_time = null;
    }

    const before = board;
    setBoard(moveLocally(board, task.id, fromColumn, toColumn, patch));

    try {
      await updateTask(task.id, { status: toColumn, ...patch });
      await refresh();
    } catch {
      setBoard(before);
      flashRejected(task.id);
    }
  }

  async function confirmSchedule(isoDate: string) {
    if (!datePicker) return;
    const { task, fromColumn } = datePicker;
    const before = board;
    setBoard(
      moveLocally(board, task.id, fromColumn, "scheduled", {
        scheduled_date: isoDate,
        scheduled_time: null,
      }),
    );
    setDatePicker(null);
    try {
      await scheduleTask(task.id, isoDate);
      await refresh();
    } catch {
      setBoard(before);
      flashRejected(task.id);
    }
  }

  async function confirmSkip(reason: string | null) {
    if (!skipPopover) return;
    const { task, fromColumn } = skipPopover;
    const before = board;
    setBoard(moveLocally(board, task.id, fromColumn, "skipped"));
    setSkipPopover(null);
    try {
      await skipTask(task.id, reason ?? undefined);
      await refresh();
    } catch {
      setBoard(before);
      flashRejected(task.id);
    }
  }

  if (loading) {
    return <p className="text-text-dim text-sm italic">Loading board…</p>;
  }

  return (
    <DndContext sensors={sensors} onDragEnd={handleDragEnd}>
      <div className="flex gap-3 overflow-x-auto pb-2 flex-1 min-h-0">
        {COLUMN_ORDER.map(({ status, label }) =>
          renderColumn(status, label, board[status as keyof BoardTasks]),
        )}
      </div>
      {datePicker && (
        <DatePickerPopover
          x={datePicker.x}
          y={datePicker.y}
          onConfirm={confirmSchedule}
          onCancel={() => setDatePicker(null)}
        />
      )}
      {skipPopover && (
        <SkipReasonPopover
          x={skipPopover.x}
          y={skipPopover.y}
          onConfirm={confirmSkip}
          onCancel={() => setSkipPopover(null)}
        />
      )}
    </DndContext>
  );
}
