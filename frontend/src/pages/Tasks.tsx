import { type DragEndEvent } from "@dnd-kit/core";
import { useCallback, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { reorderTask } from "../api/tasks";
import { DaySection } from "../components/DaySection";
import { GoalFilterBar } from "../components/GoalFilterBar";
import { QuickAddModal } from "../components/QuickAddModal";
import {
  TaskFilterBar,
  type ActiveTaskFilter,
} from "../components/TaskFilterBar";
import { TaskDetailModal } from "../components/TaskDetailModal";
import { WeekStrip } from "../components/WeekStrip";
import { WorkspaceDnd } from "../components/WorkspaceDnd";
import { TasksWorkspaceProvider } from "../contexts/TasksWorkspaceContext";
import { useBoardTasks } from "../hooks/useBoardTasks";
import { useScheduleTask } from "../hooks/useScheduleTask";
import { useWeekTasks } from "../hooks/useWeekTasks";
import { formatLocalDate } from "../lib/dates";
import type { LifeArea } from "../types/api";
import type { BoardTasks, TaskFilter, TaskResponse } from "../types/tasks";
import { ViewComponentHost, WorkspaceView } from "../viewComponents";

function getMonday(date: Date): Date {
  const day = date.getDay();
  return new Date(
    date.getFullYear(),
    date.getMonth(),
    date.getDate() - day + (day === 0 ? -6 : 1),
  );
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
  const matches = (task: TaskResponse) =>
    (!goalId || task.goal_id === goalId) && matchesLifeArea(task, area);
  return {
    pending_review: board.pending_review.filter(matches),
    confirmed: board.confirmed.filter(matches),
    scheduled: board.scheduled.filter(matches),
    in_progress: board.in_progress.filter(matches),
    done: board.done.filter(matches),
    skipped: board.skipped.filter(matches),
  };
}

export function Tasks() {
  const [searchParams, setSearchParams] = useSearchParams();
  const view = searchParams.get("view") === "board" ? "board" : "week";
  const isBoard = view === "board";
  const goalFilter = searchParams.get("goal");
  const areaParam = searchParams.get("area");
  const lifeAreaFilter: LifeArea | null =
    areaParam === "work" || areaParam === "personal" ? areaParam : null;
  const priorityParam = searchParams.get("priority");
  const parsedPriority = priorityParam
    ? Number.parseInt(priorityParam, 10)
    : Number.NaN;
  const priorityFilter =
    parsedPriority >= 1 && parsedPriority <= 5 ? parsedPriority : null;
  const taskFilter = useMemo<TaskFilter>(
    () => (priorityFilter ? { priority: priorityFilter } : {}),
    [priorityFilter],
  );
  const monday = useMemo(() => getMonday(new Date()), []);
  const weekStart = formatLocalDate(monday);
  const {
    tasks,
    total: weekTotal,
    loading,
    refresh: refreshWeek,
  } = useWeekTasks(weekStart, taskFilter);
  const {
    board,
    total: boardTotal,
    loading: boardLoading,
    refresh: refreshBoard,
  } = useBoardTasks(taskFilter);
  const { schedule, unschedule, reschedule } = useScheduleTask(weekStart);
  const [detailTask, setDetailTask] = useState<TaskResponse | null>(null);
  const [showQuickAdd, setShowQuickAdd] = useState(false);
  const today = formatLocalDate(new Date());

  const days = useMemo(
    () =>
      Array.from({ length: 7 }, (_, index) => {
        const date = new Date(monday);
        date.setDate(date.getDate() + index);
        return formatLocalDate(date);
      }),
    [monday],
  );
  const tasksByDay = useMemo(() => {
    const result: Record<string, TaskResponse[]> = Object.fromEntries(
      days.map((date) => [date, []]),
    );
    for (const task of tasks) {
      if (
        task.status !== "skipped" &&
        (!goalFilter || task.goal_id === goalFilter) &&
        matchesLifeArea(task, lifeAreaFilter) &&
        task.scheduled_date &&
        result[task.scheduled_date]
      )
        result[task.scheduled_date].push(task);
    }
    return result;
  }, [days, goalFilter, lifeAreaFilter, tasks]);
  const filteredBoard = useMemo(
    () => filterBoard(board, goalFilter, lifeAreaFilter),
    [board, goalFilter, lifeAreaFilter],
  );
  const shownCount = useMemo(() => {
    if (isBoard)
      return Object.values(filteredBoard).reduce(
        (sum, column) => sum + column.length,
        0,
      );
    return Object.values(tasksByDay).reduce((sum, day) => sum + day.length, 0);
  }, [isBoard, filteredBoard, tasksByDay]);
  const activeFilters: ActiveTaskFilter[] = priorityFilter
    ? [
        {
          key: "priority",
          label: `Priority: P${priorityFilter}`,
          onRemove: () => setPriorityFilter(null),
        },
      ]
    : [];

  function setView(next: "week" | "board") {
    const params = new URLSearchParams(searchParams);
    if (next === "board") params.set("view", "board");
    else params.delete("view");
    setSearchParams(params, { replace: true });
  }

  function setGoalFilter(goalId: string | null) {
    const params = new URLSearchParams(searchParams);
    if (goalId) params.set("goal", goalId);
    else params.delete("goal");
    setSearchParams(params, { replace: true });
  }

  function setLifeAreaFilter(area: LifeArea | null) {
    const params = new URLSearchParams(searchParams);
    if (area) params.set("area", area);
    else params.delete("area");
    setSearchParams(params, { replace: true });
  }

  function setPriorityFilter(priority: number | null) {
    const params = new URLSearchParams(searchParams);
    if (priority) params.set("priority", String(priority));
    else params.delete("priority");
    setSearchParams(params, { replace: true });
  }

  const handleWeekDragEnd = useCallback(
    async (event: DragEndEvent) => {
      const source = event.active.data.current as
        | Record<string, unknown>
        | undefined;
      const target = event.over?.data.current as
        | Record<string, unknown>
        | undefined;
      if (!source || !target) return;
      const task = source.task as TaskResponse;
      const targetTask = target.task as TaskResponse | undefined;
      if (
        source.type === "scheduled" &&
        target.type === "scheduled" &&
        targetTask &&
        targetTask.scheduled_date === task.scheduled_date &&
        targetTask.id !== task.id
      ) {
        const dayTasks = tasksByDay[task.scheduled_date ?? ""] ?? [];
        const fromIndex = dayTasks.findIndex((item) => item.id === task.id);
        const toIndex = dayTasks.findIndex((item) => item.id === targetTask.id);
        if (fromIndex >= 0 && toIndex >= 0)
          await reorderTask(
            task.id,
            toIndex > fromIndex
              ? { after_task_id: targetTask.id }
              : { before_task_id: targetTask.id },
          );
        return;
      }
      if (target.zone === "day") {
        const date = target.date as string;
        if (source.type === "backlog") schedule({ task, date });
        else if (source.type === "scheduled" && task.scheduled_date !== date)
          reschedule({ task, date });
      } else if (target.zone === "backlog" && source.type === "scheduled") {
        unschedule({ task });
      }
    },
    [reschedule, schedule, tasksByDay, unschedule],
  );

  return (
    <TasksWorkspaceProvider openTaskDetail={setDetailTask}>
      <div className={isBoard ? "flex h-full min-h-0 flex-col" : "py-8"}>
        <div className="mb-4 flex items-center justify-between">
          <div className="flex items-baseline gap-4">
            <div
              className="hidden items-baseline gap-1 md:flex"
              role="tablist"
              aria-label="Tasks view"
            >
              {(["week", "board"] as const).map((option) => (
                <button
                  key={option}
                  role="tab"
                  aria-selected={view === option}
                  onClick={() => setView(option)}
                  className={`px-1 font-serif text-hero font-normal tracking-tight transition-colors ${view === option ? "text-text-primary" : "text-text-disabled hover:text-text-muted"}`}
                >
                  {option === "week" ? "Week" : "Board"}
                </button>
              ))}
            </div>
            {isBoard && (
              <span className="text-xs text-text-dim">by status</span>
            )}
          </div>
          <button
            onClick={() => setShowQuickAdd(true)}
            className="rounded-md bg-text-primary px-4 py-2 text-xs font-medium text-bg-page"
          >
            + Add
          </button>
        </div>
        <TaskFilterBar
          priority={priorityFilter}
          onPriorityChange={setPriorityFilter}
          shown={shownCount}
          total={isBoard ? boardTotal : weekTotal}
          activeFilters={activeFilters}
        >
          {([null, "work", "personal"] as const).map((area) => (
            <button
              key={area ?? "all"}
              type="button"
              onClick={() => setLifeAreaFilter(area)}
              className={`rounded-full border px-3 py-1.5 text-label transition-colors ${lifeAreaFilter === area ? "border-accent-gold bg-accent-gold-pale text-text-primary" : "border-transparent bg-bg-chip text-text-muted hover:bg-border-subtle"}`}
            >
              {area === null ? "All" : area === "work" ? "Work" : "Personal"}
            </button>
          ))}
          <GoalFilterBar
            value={goalFilter}
            onChange={setGoalFilter}
            lifeArea={lifeAreaFilter}
          />
        </TaskFilterBar>
        {isBoard ? (
          <WorkspaceView onAction={() => void refreshBoard()}>
            {boardLoading ? (
              <p className="text-sm italic text-text-dim">Loading tasks…</p>
            ) : (
              <ViewComponentHost
                form="workspace"
                componentId="tasks.board"
                payload={{ board: filteredBoard }}
                onOpenDetail={(task: TaskResponse) => setDetailTask(task)}
                onActionComplete={() => void refreshBoard()}
              />
            )}
          </WorkspaceView>
        ) : (
          <WorkspaceDnd onDragEnd={handleWeekDragEnd}>
            <div className="mx-auto max-w-[640px]">
              <WeekStrip weekStart={monday} />
              {loading ? (
                <p className="text-sm italic text-text-dim">Loading tasks…</p>
              ) : (
                days
                  .filter(
                    (date) =>
                      (tasksByDay[date]?.length ?? 0) > 0 || date >= today,
                  )
                  .map((date) => (
                    <DaySection
                      key={date}
                      date={date}
                      tasks={tasksByDay[date] ?? []}
                      isToday={date === today}
                      onUpdate={() => void refreshWeek()}
                      onOpenDetail={setDetailTask}
                    />
                  ))
              )}
            </div>
          </WorkspaceDnd>
        )}
        {showQuickAdd && (
          <QuickAddModal
            onClose={() => setShowQuickAdd(false)}
            onCreated={() => {
              setShowQuickAdd(false);
              void refreshBoard();
              void refreshWeek();
            }}
          />
        )}
        {detailTask && (
          <TaskDetailModal
            task={detailTask}
            onClose={() => setDetailTask(null)}
            onUpdate={() => {
              void refreshBoard();
              void refreshWeek();
            }}
          />
        )}
      </div>
    </TasksWorkspaceProvider>
  );
}

export default Tasks;
