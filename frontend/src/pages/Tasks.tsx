import { type DragEndEvent } from "@dnd-kit/core";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { reorderTask } from "../api/tasks";
import { DaySection } from "../components/DaySection";
import { GoalFilterBar } from "../components/GoalFilterBar";
import { QuickAddModal } from "../components/QuickAddModal";
import { TaskBoard } from "../components/TaskBoard";
import { TaskDetailModal } from "../components/TaskDetailModal";
import type { TasksView } from "../components/TasksViewTabs";
import { WeekStrip } from "../components/WeekStrip";
import { useBacklog } from "../hooks/useBacklog";
import { useBoardTasks } from "../hooks/useBoardTasks";
import { useScheduleTask } from "../hooks/useScheduleTask";
import { useWeekTasks } from "../hooks/useWeekTasks";
import { formatLocalDate } from "../lib/dates";
import { tasksPageStore, useTasksPageStore } from "../stores/tasksPageStore";
import type { BoardTasks, Task } from "../types/api";

function getMonday(d: Date): Date {
  const day = d.getDay();
  const diff = d.getDate() - day + (day === 0 ? -6 : 1);
  return new Date(d.getFullYear(), d.getMonth(), diff);
}

function filterBoardByGoal(board: BoardTasks, goalId: string): BoardTasks {
  return {
    pending_review: board.pending_review.filter((t) => t.goal_id === goalId),
    confirmed: board.confirmed.filter((t) => t.goal_id === goalId),
    scheduled: board.scheduled.filter((t) => t.goal_id === goalId),
    in_progress: board.in_progress.filter((t) => t.goal_id === goalId),
    done: board.done.filter((t) => t.goal_id === goalId),
    skipped: board.skipped.filter((t) => t.goal_id === goalId),
  };
}

export default function Tasks() {
  const [searchParams, setSearchParams] = useSearchParams();
  const view: TasksView =
    searchParams.get("view") === "board" ? "board" : "week";
  const isBoard = view === "board";
  const goalFilter = searchParams.get("goal");

  const monday = useMemo(() => getMonday(new Date()), []);
  const weekStart = formatLocalDate(monday);
  const { tasks, loading } = useWeekTasks(weekStart);
  // backlog kept warm in cache for the rail
  useBacklog();
  const {
    board,
    setBoard,
    loading: boardLoading,
    refresh: refreshBoard,
  } = useBoardTasks();
  const [detailTask, setDetailTask] = useState<Task | null>(null);
  const [showQuickAdd, setShowQuickAdd] = useState(false);
  const { schedule, unschedule, reschedule } = useScheduleTask(weekStart);
  const { removeSuggestion } = useTasksPageStore();

  const today = formatLocalDate(new Date());

  const days = useMemo(
    () =>
      Array.from({ length: 7 }, (_, i) => {
        const d = new Date(monday);
        d.setDate(d.getDate() + i);
        return formatLocalDate(d);
      }),
    [monday],
  );

  const tasksByDay = useMemo(() => {
    const map: Record<string, Task[]> = {};
    for (const d of days) map[d] = [];
    for (const t of tasks) {
      if (t.status === "skipped") continue;
      if (goalFilter && t.goal_id !== goalFilter) continue;
      if (t.scheduled_date && map[t.scheduled_date]) {
        map[t.scheduled_date].push(t);
      }
    }
    return map;
  }, [tasks, days, goalFilter]);

  const filteredBoard = useMemo(
    () => (goalFilter ? filterBoardByGoal(board, goalFilter) : board),
    [board, goalFilter],
  );

  function setView(v: TasksView) {
    const next = new URLSearchParams(searchParams);
    if (v === "board") next.set("view", "board");
    else next.delete("view");
    setSearchParams(next, { replace: true });
  }

  function setGoalFilter(goalId: string | null) {
    const next = new URLSearchParams(searchParams);
    if (goalId) next.set("goal", goalId);
    else next.delete("goal");
    setSearchParams(next, { replace: true });
  }

  const handleDragEnd = useCallback(
    async (event: DragEndEvent) => {
      const source = event.active.data.current as
        | Record<string, unknown>
        | undefined;
      const target = event.over?.data.current as
        | Record<string, unknown>
        | undefined;
      if (!source || !target) return;

      const sourceType = source.type as string;
      const task = source.task as Task;

      // Within-day reorder: dropped on another scheduled task on the same day.
      const targetTask = target.task as Task | undefined;
      const targetType = target.type as string | undefined;
      if (
        sourceType === "scheduled" &&
        targetType === "scheduled" &&
        targetTask &&
        targetTask.scheduled_date === task.scheduled_date &&
        targetTask.id !== task.id
      ) {
        const dayTasks = tasksByDay[task.scheduled_date ?? ""] ?? [];
        const fromIdx = dayTasks.findIndex((t) => t.id === task.id);
        const toIdx = dayTasks.findIndex((t) => t.id === targetTask.id);
        const movedDown = toIdx > fromIdx;
        try {
          await reorderTask(
            task.id,
            movedDown
              ? { after_task_id: targetTask.id }
              : { before_task_id: targetTask.id },
          );
        } catch {
          // Swallow — week query will refresh and revert visually.
        }
        return;
      }

      // Within-backlog-rail reorder: backlog → backlog with a target task.
      if (
        sourceType === "backlog" &&
        targetType === "backlog" &&
        targetTask &&
        targetTask.id !== task.id
      ) {
        try {
          await reorderTask(task.id, { before_task_id: targetTask.id });
        } catch {
          /* refresh will revert */
        }
        return;
      }

      const zone = target.zone as string;

      if (zone === "day") {
        const date = target.date as string;
        if (sourceType === "backlog") {
          schedule({ task, date });
        } else if (sourceType === "suggestion") {
          schedule({
            task,
            date,
            time: (source.suggestedTime as string) ?? undefined,
          });
          removeSuggestion?.(task.id);
        } else if (sourceType === "scheduled" && task.scheduled_date !== date) {
          reschedule({ task, date });
        }
      } else if (zone === "backlog") {
        if (sourceType === "scheduled") {
          unschedule({ task });
        }
      }
    },
    [schedule, unschedule, reschedule, removeSuggestion, tasksByDay],
  );

  useEffect(() => {
    tasksPageStore.register({
      onDragEnd: handleDragEnd,
      openTaskDetail: setDetailTask,
    });
    return () => tasksPageStore.clear();
  }, [handleDragEnd]);

  return (
    <div className={isBoard ? "flex flex-col h-[calc(100vh-100px)]" : ""}>
      <div className="flex items-center justify-between mb-4">
        <div className="flex items-baseline gap-4">
          <div
            className="hidden md:flex items-baseline gap-1"
            role="tablist"
            aria-label="Tasks view"
          >
            {(["week", "board"] as const).map((v) => (
              <button
                key={v}
                role="tab"
                aria-selected={view === v}
                onClick={() => setView(v)}
                className={`font-serif text-[22px] font-normal tracking-tight px-1 transition-colors ${
                  view === v
                    ? "text-text-primary"
                    : "text-text-disabled hover:text-text-muted"
                }`}
              >
                {v === "week" ? "Week" : "Board"}
              </button>
            ))}
          </div>
          {isBoard && (
            <span className="text-[12px] text-text-dim">by status</span>
          )}
        </div>
        <button
          onClick={() => setShowQuickAdd(true)}
          className="bg-text-primary text-bg-page px-4 py-2 rounded-[5px] text-xs font-medium"
        >
          + Add
        </button>
      </div>

      <GoalFilterBar value={goalFilter} onChange={setGoalFilter} />

      {isBoard ? (
        <TaskBoard
          board={filteredBoard}
          setBoard={setBoard}
          loading={boardLoading}
          refresh={refreshBoard}
          onOpenDetail={setDetailTask}
        />
      ) : (
        <div className="max-w-[640px] mx-auto">
          <WeekStrip weekStart={monday} />

          {loading ? (
            <p className="text-text-dim text-sm italic">Loading tasks…</p>
          ) : (
            days
              .filter((d) => (tasksByDay[d]?.length ?? 0) > 0 || d >= today)
              .map((d) => (
                <DaySection
                  key={d}
                  date={d}
                  tasks={tasksByDay[d] ?? []}
                  isToday={d === today}
                  onUpdate={() => {}}
                  onOpenDetail={setDetailTask}
                />
              ))
          )}
        </div>
      )}

      {showQuickAdd && (
        <QuickAddModal
          onClose={() => setShowQuickAdd(false)}
          onCreated={() => {
            setShowQuickAdd(false);
            refreshBoard();
          }}
        />
      )}

      {detailTask && (
        <TaskDetailModal
          task={detailTask}
          onClose={() => setDetailTask(null)}
          onUpdate={() => {
            refreshBoard();
          }}
        />
      )}
    </div>
  );
}
