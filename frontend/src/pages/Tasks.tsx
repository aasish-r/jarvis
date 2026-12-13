import { type DragEndEvent } from "@dnd-kit/core";
import { useCallback, useMemo, useState } from "react";
import { getTask, reorderTask } from "../api/tasks";
import { DaySection } from "../components/DaySection";
import { GoalFilterBar } from "../components/GoalFilterBar";
import { QuickAddModal } from "../components/QuickAddModal";
import { TaskFilterBar } from "../components/TaskFilterBar";
import { TaskDetailModal } from "../components/TaskDetailModal";
import { WeekStrip } from "../components/WeekStrip";
import { WorkspaceDnd } from "../components/WorkspaceDnd";
import { TasksWorkspaceProvider } from "../contexts/TasksWorkspaceContext";
import { useBoardTasks } from "../hooks/useBoardTasks";
import { useQuotas } from "../hooks/useQuotas";
import { useScheduleTask } from "../hooks/useScheduleTask";
import { useTaskFilterState } from "../hooks/useTaskFilterState";
import { useWeekTasks } from "../hooks/useWeekTasks";
import { formatLocalDate, getMonday } from "../lib/dates";
import { duePresets, scheduledPresets } from "../lib/taskFilters";
import type { TaskResponse } from "../types/tasks";
import { Button } from "../ui";
import { ViewComponentHost, WorkspaceView } from "../viewComponents";

export function Tasks() {
  const {
    filter: taskFilter,
    view,
    chips: activeFilters,
    setPriority,
    setArea,
    setGoal,
    setDue,
    setScheduled,
    setView,
    clearAll,
  } = useTaskFilterState();
  const isBoard = view === "board";
  const lifeAreaFilter = taskFilter.life_area ?? null;
  const priorityFilter = taskFilter.priority ?? null;
  const goalFilter = taskFilter.goal_id ?? null;

  const monday = useMemo(() => getMonday(new Date()), []);
  const weekStart = formatLocalDate(monday);
  const today = formatLocalDate(new Date());
  const duePresetOptions = useMemo(
    () => duePresets(today, weekStart),
    [today, weekStart],
  );
  const scheduledPresetOptions = useMemo(
    () => scheduledPresets(today, weekStart),
    [today, weekStart],
  );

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
  // The week's quota lines. A quota is a cadence, not a row, so it never appears
  // in `tasks`: this derived read is the one line above the columns.
  const { quotas } = useQuotas(weekStart);
  const { schedule, unschedule, reschedule } = useScheduleTask(weekStart);
  const [detailTask, setDetailTask] = useState<TaskResponse | null>(null);
  const [showQuickAdd, setShowQuickAdd] = useState(false);

  const refreshBoth = useCallback(() => {
    void refreshBoard();
    void refreshWeek();
  }, [refreshBoard, refreshWeek]);

  // A similar-task candidate from quick-add is an existing row, so open it in
  // the one detail editor and drop the draft instead of creating a duplicate.
  // A failed read rejects so quick-add can keep the draft and report it.
  async function openSimilarTask(taskId: string) {
    const fetched = await getTask(taskId);
    setDetailTask(fetched);
    setShowQuickAdd(false);
  }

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
      // Week is the adherence surface: a system-closed (Missed) occurrence keeps
      // its day's evidence, while a user's own skip keeps today's hiding.
      const hiddenUserSkip = task.status === "skipped" && task.missed !== true;
      if (!hiddenUserSkip && task.scheduled_date && result[task.scheduled_date])
        result[task.scheduled_date].push(task);
    }
    return result;
  }, [days, tasks]);
  // X is what this view actually renders; Y is the same view's own pool from
  // `X-Total-Count`, so a filter reads "Showing 6 of 20" not "6 of 43".
  const shownCount = useMemo(() => {
    if (isBoard)
      return Object.values(board).reduce(
        (sum, column) => sum + column.length,
        0,
      );
    return Object.values(tasksByDay).reduce((sum, day) => sum + day.length, 0);
  }, [isBoard, board, tasksByDay]);

  const dueRange = {
    after: taskFilter.due_after ?? null,
    before: taskFilter.due_before ?? null,
  };
  const scheduledRange = {
    after: taskFilter.scheduled_after ?? null,
    before: taskFilter.scheduled_before ?? null,
  };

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
      <div className={isBoard ? "flex h-full min-h-0 flex-col" : "pb-8"}>
        <div className="mb-4 flex items-center justify-between">
          <div className="flex items-baseline gap-4">
            <div
              className="hidden items-baseline gap-1 md:flex"
              role="tablist"
              aria-label="Tasks view"
            >
              {(["week", "board"] as const).map((option) => (
                <Button
                  key={option}
                  role="tab"
                  variant={view === option ? "ghost" : "quiet"}
                  size="sm"
                  aria-selected={view === option}
                  onClick={() => setView(option)}
                  className="px-1 font-serif text-hero font-normal"
                >
                  {option === "week" ? "Week" : "Board"}
                </Button>
              ))}
            </div>
            {isBoard && (
              <span className="text-xs text-text-dim">by status</span>
            )}
          </div>
          <Button size="sm" onClick={() => setShowQuickAdd(true)}>
            + Add
          </Button>
        </div>
        <TaskFilterBar
          priority={priorityFilter}
          onPriorityChange={setPriority}
          due={dueRange}
          onDueChange={setDue}
          duePresets={duePresetOptions}
          scheduled={scheduledRange}
          onScheduledChange={setScheduled}
          scheduledPresets={scheduledPresetOptions}
          shown={shownCount}
          total={isBoard ? boardTotal : weekTotal}
          activeFilters={activeFilters}
          onClearAll={clearAll}
        >
          {([null, "work", "personal"] as const).map((area) => (
            <Button
              key={area ?? "all"}
              variant={lifeAreaFilter === area ? "gold-outline" : "quiet"}
              size="sm"
              aria-pressed={lifeAreaFilter === area}
              onClick={() => setArea(area)}
              className="rounded-pill"
            >
              {area === null ? "All" : area === "work" ? "Work" : "Personal"}
            </Button>
          ))}
          <GoalFilterBar
            value={goalFilter}
            onChange={setGoal}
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
                payload={{ board }}
                onOpenDetail={(task: TaskResponse) => setDetailTask(task)}
                onActionComplete={() => void refreshBoard()}
              />
            )}
          </WorkspaceView>
        ) : (
          <WorkspaceDnd onDragEnd={handleWeekDragEnd}>
            <div className="mx-auto max-w-[640px]">
              {quotas.length > 0 ? (
                <ul
                  data-testid="week-quota-summary"
                  aria-label="Quotas this week"
                  className="mb-2 flex flex-col gap-1"
                >
                  {quotas.map((quota) => (
                    <li
                      key={quota.series_id}
                      className="text-xs text-text-muted"
                    >
                      <span className="text-text-primary">{quota.title}</span>
                      {" · "}
                      {quota.progress_label}
                    </li>
                  ))}
                </ul>
              ) : null}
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
              refreshBoth();
            }}
            onOpenTask={(taskId) => void openSimilarTask(taskId)}
          />
        )}
        {detailTask && (
          <TaskDetailModal
            task={detailTask}
            onClose={() => setDetailTask(null)}
            onUpdate={refreshBoth}
          />
        )}
      </div>
    </TasksWorkspaceProvider>
  );
}

export default Tasks;
