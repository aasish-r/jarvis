import type { DragEndEvent } from "@dnd-kit/core";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import {
  reorderTask,
  scheduleTask,
  skipTask,
  startTask,
  updateTask,
} from "../api/tasks";
import { BoardCard } from "../components/BoardCard";
import { BoardColumn } from "../components/BoardColumn";
import { DatePickerPopover } from "../components/DatePickerPopover";
import { SkipReasonPopover } from "../components/SkipReasonPopover";
import { WorkspaceDnd } from "../components/WorkspaceDnd";
import { useTasksWorkspace } from "../contexts/TasksWorkspaceContext";
import { isOverdue } from "../lib/taskPresentation";
import { canTransition } from "../lib/taskStatus";
import type { BoardStatus, BoardTasks, TaskResponse } from "../types/tasks";
import type { ViewComponentProps } from "./registry";
import { TaskSummaryList } from "./TaskSummaryList";
import { useViewActions } from "./ViewActionsContext";

export interface TaskBoardPayload extends Record<string, unknown> {
  board: BoardTasks;
}

interface TaskBoardViewProps extends ViewComponentProps<TaskBoardPayload> {
  /**
   * Workspace-only affordance. When provided the board becomes the interactive,
   * drag-and-drop surface and cards open the heavy detail editor; the Pane host
   * omits it, so the board stays static there.
   */
  onOpenDetail?: (task: TaskResponse) => void;
  /** Called after a write resolves so a Workspace can refetch. */
  onActionComplete?: () => void;
}

const COLUMN_ORDER: { status: BoardStatus; label: string }[] = [
  { status: "pending_review", label: "Pending review" },
  { status: "confirmed", label: "Backlog" },
  { status: "scheduled", label: "Scheduled" },
  { status: "in_progress", label: "In progress" },
  { status: "done", label: "Done" },
  { status: "skipped", label: "Skipped" },
];

function sortFor(status: BoardStatus, tasks: TaskResponse[]): TaskResponse[] {
  const rank = (t: TaskResponse) => t.sort_rank ?? 0;

  if (status === "scheduled") {
    const overdue: TaskResponse[] = [];
    const upcoming: TaskResponse[] = [];
    for (const t of tasks) {
      if (isOverdue(t)) overdue.push(t);
      else upcoming.push(t);
    }
    const cmp = (a: TaskResponse, b: TaskResponse) =>
      a.priority - b.priority || rank(a) - rank(b);
    overdue.sort(cmp);
    upcoming.sort(cmp);
    return [...overdue, ...upcoming];
  }

  return [...tasks].sort(
    (a, b) => a.priority - b.priority || rank(a) - rank(b),
  );
}

function overdueCountFor(tasks: TaskResponse[]): number {
  return tasks.filter((t) => isOverdue(t)).length;
}

/** One board column: sorted tasks plus the header counts both forms render. */
interface BoardColumnData {
  status: BoardStatus;
  label: string;
  tasks: TaskResponse[];
  count: number;
  overdueCount: number;
}

/** Build the six columns once: fixed order, priority sort, overdue accounting. */
function buildBoardColumns(board: BoardTasks): BoardColumnData[] {
  return COLUMN_ORDER.map(({ status, label }) => {
    const tasks = sortFor(status, board[status] ?? []);
    return {
      status,
      label,
      tasks,
      count: tasks.length,
      // Only the Scheduled column can show overdue tasks.
      overdueCount: status === "scheduled" ? overdueCountFor(tasks) : 0,
    };
  });
}

/**
 * The board's one column renderer, used by both forms. It owns the column
 * header (label, count, overdue suffix) and hands the card slot to the form:
 * the Pane passes a `TaskSummaryList`, the Workspace its BoardCard/DnD cards.
 */
function BoardColumns({
  columns,
  form,
  cardSlot,
}: {
  columns: BoardColumnData[];
  form: "pane" | "workspace";
  cardSlot: (column: BoardColumnData) => ReactNode;
}) {
  return (
    <>
      {columns.map((column) => {
        const cards = cardSlot(column);
        if (form === "workspace") {
          return (
            <BoardColumn
              key={column.status}
              status={column.status}
              label={column.label}
              count={column.count}
              overdueCount={column.overdueCount}
            >
              {cards}
            </BoardColumn>
          );
        }
        return (
          <section key={column.status}>
            <div className="mb-2 flex items-center justify-between">
              <h3 className="text-label uppercase tracking-label text-text-dim">
                {column.label}
              </h3>
              <span className="text-label text-text-dim">
                {column.count}
                {column.overdueCount > 0
                  ? ` (${column.overdueCount} overdue)`
                  : ""}
              </span>
            </div>
            {cards}
          </section>
        );
      })}
    </>
  );
}

/**
 * The task board: status columns with priority/rank ordering. In the Workspace
 * it owns drag-and-drop through `WorkspaceDnd` (cross-column moves and
 * within-column reorders); in the Pane it renders the same columns as a static
 * summary list with its allowlisted inline actions.
 */
export function TaskBoardView({
  payload,
  componentId,
  actions,
  onOpenDetail,
  onActionComplete,
}: TaskBoardViewProps) {
  const { register } = useTasksWorkspace();
  const viewActions = useViewActions();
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

  const columns = buildBoardColumns(payload.board);

  const flashRejected = useCallback((taskId: string) => {
    setRejectedId(taskId);
    window.setTimeout(
      () => setRejectedId((id) => (id === taskId ? null : id)),
      600,
    );
  }, []);

  const flashCompleting = useCallback((taskId: string) => {
    setCompletingId(taskId);
    window.setTimeout(
      () => setCompletingId((id) => (id === taskId ? null : id)),
      200,
    );
  }, []);

  useEffect(() => {
    if (!onOpenDetail) return;
    register({ flashCompleting });
    return () => register({ flashCompleting: () => {} });
  }, [register, flashCompleting, onOpenDetail]);

  const refresh = onActionComplete;

  /**
   * Route a board write through the View Component's allowlist so it runs on
   * the trust spine (and records undo); fall back to the raw task API when the
   * board is rendered outside the Conversation (e.g. an isolated test).
   */
  async function invokeWrite(
    actionId: string,
    params: Record<string, unknown>,
    fallback: () => Promise<unknown>,
  ) {
    if (viewActions && componentId) {
      await viewActions.invokeAction(componentId, actionId, params);
    } else {
      await fallback();
    }
    refresh?.();
  }

  async function handleDragEnd(event: DragEndEvent) {
    const over = event.over;
    const active = event.active;
    if (!over) return;

    const task = active.data.current?.task as TaskResponse | undefined;
    const fromColumn = active.data.current?.fromColumn as
      | BoardStatus
      | undefined;
    if (!task || !fromColumn) return;

    const toColumnFromColumn = over.data.current?.columnStatus as
      | BoardStatus
      | undefined;
    const overTask = over.data.current?.task as TaskResponse | undefined;
    const overFromColumn = over.data.current?.fromColumn as
      | BoardStatus
      | undefined;

    // Within-column reorder: dropped on another card in the same column.
    if (overTask && overFromColumn === fromColumn && overTask.id !== task.id) {
      const items =
        columns.find((column) => column.status === fromColumn)?.tasks ?? [];
      const fromIdx = items.findIndex((t) => t.id === task.id);
      const toIdx = items.findIndex((t) => t.id === overTask.id);
      if (fromIdx === -1 || toIdx === -1) return;
      const movedDown = toIdx > fromIdx;
      const args = movedDown
        ? { after_task_id: overTask.id }
        : { before_task_id: overTask.id };
      try {
        await invokeWrite("reorder", { task_id: task.id, ...args }, () =>
          reorderTask(task.id, args),
        );
      } catch {
        flashRejected(task.id);
      }
      return;
    }

    const toColumn = toColumnFromColumn;
    if (!toColumn) return;
    if (fromColumn === toColumn) return;
    if (!canTransition(fromColumn, toColumn)) {
      flashRejected(task.id);
      return;
    }

    const rect = (event.active.rect.current.translated ??
      event.active.rect.current.initial) as {
      left: number;
      top: number;
    } | null;

    if (toColumn === "scheduled") {
      setDatePicker({
        task,
        fromColumn,
        x: rect?.left ?? window.innerWidth / 2,
        y: rect?.top ?? window.innerHeight / 2,
      });
      return;
    }

    if (toColumn === "skipped") {
      setSkipPopover({
        task,
        fromColumn,
        x: rect?.left ?? window.innerWidth / 2,
        y: rect?.top ?? window.innerHeight / 2,
      });
      return;
    }

    try {
      if (toColumn === "done") {
        await invokeWrite("complete", { task_id: task.id }, () =>
          updateTask(task.id, { status: toColumn }),
        );
      } else if (toColumn === "confirmed") {
        await invokeWrite("defer", { task_id: task.id }, () =>
          updateTask(task.id, {
            status: toColumn,
            scheduled_date: null,
            scheduled_time: null,
          }),
        );
      } else {
        await invokeWrite("start", { task_id: task.id }, () =>
          startTask(task.id),
        );
      }
    } catch {
      flashRejected(task.id);
    }
  }

  async function confirmSchedule(isoDate: string) {
    if (!datePicker) return;
    const { task } = datePicker;
    setDatePicker(null);
    try {
      await invokeWrite(
        "reschedule",
        { task_id: task.id, scheduled_date: isoDate },
        () => scheduleTask(task.id, isoDate),
      );
    } catch {
      flashRejected(task.id);
    }
  }

  async function confirmSkip(reason: string | null) {
    if (!skipPopover) return;
    const { task } = skipPopover;
    setSkipPopover(null);
    try {
      await invokeWrite(
        "skip",
        { task_id: task.id, ...(reason ? { reason } : {}) },
        () => skipTask(task.id, reason ?? undefined),
      );
    } catch {
      flashRejected(task.id);
    }
  }

  if (!onOpenDetail) {
    return (
      <div className="space-y-5" data-testid="tasks-board-view">
        <BoardColumns
          columns={columns}
          form="pane"
          cardSlot={(column) => (
            <TaskSummaryList
              tasks={column.tasks}
              emptyLabel={`Nothing in ${column.label.toLowerCase()}.`}
              componentId={componentId}
              actions={actions}
              onActionComplete={onActionComplete}
              testId={`tasks-board-column-${column.status}`}
            />
          )}
        />
      </div>
    );
  }

  return (
    <WorkspaceDnd onDragEnd={handleDragEnd}>
      <div
        className="flex gap-3 overflow-x-auto pb-2 flex-1 min-h-0"
        data-testid="tasks-board-view"
      >
        <BoardColumns
          columns={columns}
          form="workspace"
          cardSlot={(column) =>
            column.tasks.map((task, i) => {
              const showDivider =
                column.status === "scheduled" &&
                column.overdueCount > 0 &&
                i === column.overdueCount;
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
                    column={column.status}
                    onOpen={onOpenDetail}
                    completing={completingId === task.id}
                  />
                </div>
              );
            })
          }
        />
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
    </WorkspaceDnd>
  );
}

// Re-exported so the Tasks Workspace can use the same column set.
export { COLUMN_ORDER };
