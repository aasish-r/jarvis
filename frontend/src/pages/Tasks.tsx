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
import { tasksPageStore } from "../stores/tasksPageStore";
import type { LifeArea } from "../types/api";
import type { BoardTasks, TaskResponse } from "../types/tasks";

function getMonday(d: Date): Date {
  const day = d.getDay();
  const diff = d.getDate() - day + (day === 0 ? -6 : 1);
  return new Date(d.getFullYear(), d.getMonth(), diff);
}

function matchesLifeArea(
  task: { life_area?: LifeArea },
  area: LifeArea | null,
) {
  return area === null || (task.life_area ?? "personal") === area;
}

function filterBoard(
  board: BoardTasks,
  goalId: string | null,
  area: LifeArea | null,
): BoardTasks {
  return {
    pending_review: board.pending_review.filter(
      (t) => (goalId ? t.goal_id === goalId : true) && matchesLifeArea(t, area),
    ),
    confirmed: board.confirmed.filter(
      (t) => (goalId ? t.goal_id === goalId : true) && matchesLifeArea(t, area),
    ),
    scheduled: board.scheduled.filter(
      (t) => (goalId ? t.goal_id === goalId : true) && matchesLifeArea(t, area),
    ),
    in_progress: board.in_progress.filter(
      (t) => (goalId ? t.goal_id === goalId : true) && matchesLifeArea(t, area),
    ),
    done: board.done.filter(
      (t) => (goalId ? t.goal_id === goalId : true) && matchesLifeArea(t, area),
    ),
    skipped: board.skipped.filter(
      (t) => (goalId ? t.goal_id === goalId : true) && matchesLifeArea(t, area),
    ),
  };
}

export default function Tasks() {
  const [searchParams, setSearchParams] = useSearchParams();
  const view: TasksView =
    searchParams.get("view") === "board" ? "board" : "week";
  const isBoard = view === "board";
  const goalFilter = searchParams.get("goal");
  const areaParam = searchParams.get("area");
  const lifeAreaFilter: LifeArea | null =
    areaParam === "work" || areaParam === "personal" ? areaParam : null;

  const monday = useMemo(() => getMonday(new Date()), []);
  const weekStart = formatLocalDate(monday);
  const { tasks, loading, refresh: refreshWeek } = useWeekTasks(weekStart);
  // backlog kept warm in cache for the rail
  useBacklog();
  const {
    board,
    setBoard,
    loading: boardLoading,
    refresh: refreshBoard,
  } = useBoardTasks();
  const [detailTask, setDetailTask] = useState<TaskResponse | null>(null);
  const [showQuickAdd, setShowQuickAdd] = useState(false);
  const { schedule, unschedule, reschedule } = useScheduleTask(weekStart);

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
    const map: Record<string, TaskResponse[]> = {};
    for (const d of days) map[d] = [];
    for (const t of tasks) {
      if (t.status === "skipped") continue;
      if (goalFilter && t.goal_id !== goalFilter) continue;
      if (!matchesLifeArea(t, lifeAreaFilter)) continue;
      if (t.scheduled_date && map[t.scheduled_date]) {
        map[t.scheduled_date].push(t);
      }
    }
    return map;
  }, [tasks, days, goalFilter, lifeAreaFilter]);

  const filteredBoard = useMemo(
    () => filterBoard(board, goalFilter, lifeAreaFilter),
    [board, goalFilter, lifeAreaFilter],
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

  function setLifeAreaFilter(area: LifeArea | null) {
    const next = new URLSearchParams(searchParams);
    if (area) next.set("area", area);
    else next.delete("area");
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
      const task = source.task as TaskResponse;

      // Within-day reorder: dropped on another scheduled task on the same day.
      const targetTask = target.task as TaskResponse | undefined;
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
          tasksPageStore.getSnapshot().removeSuggestion?.(task.id);
        } else if (sourceType === "scheduled" && task.scheduled_date !== date) {
          reschedule({ task, date });
        }
      } else if (zone === "backlog") {
        if (sourceType === "scheduled") {
          unschedule({ task });
        }
      }
    },
    [schedule, unschedule, reschedule, tasksByDay],
  );

  useEffect(() => {
    tasksPageStore.register({
      onDragEnd: handleDragEnd,
      openTaskDetail: setDetailTask,
    });
    return () =>
      tasksPageStore.register({ onDragEnd: null, openTaskDetail: null });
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
                className={`font-serif text-hero font-normal tracking-tight px-1 transition-colors ${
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
            <span className="text-xs text-text-dim">by status</span>
          )}
        </div>
        <button
          onClick={() => setShowQuickAdd(true)}
          className="bg-text-primary text-bg-page px-4 py-2 rounded-md text-xs font-medium"
        >
          + Add
        </button>
      </div>

      <div className="flex items-center gap-2 mb-4">
        {([null, "work", "personal"] as const).map((area) => {
          const active = lifeAreaFilter === area;
          return (
            <button
              key={area ?? "all"}
              type="button"
              onClick={() => setLifeAreaFilter(area)}
              className={`px-3 py-1.5 rounded-full text-label border transition-colors ${
                active
                  ? "bg-accent-gold-pale border-accent-gold text-text-primary"
                  : "bg-bg-chip border-transparent text-text-muted hover:bg-border-subtle"
              }`}
            >
              {area === null ? "All" : area === "work" ? "Work" : "Personal"}
            </button>
          );
        })}
      </div>
      <GoalFilterBar
        value={goalFilter}
        onChange={setGoalFilter}
        lifeArea={lifeAreaFilter}
      />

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
            refreshWeek();
          }}
        />
      )}
    </div>
  );
}
