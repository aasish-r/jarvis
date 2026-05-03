import { type DragEndEvent } from "@dnd-kit/core";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { DaySection } from "../components/DaySection";
import { InlineTaskInput } from "../components/InlineTaskInput";
import { TaskBoard } from "../components/TaskBoard";
import { TaskDetailModal } from "../components/TaskDetailModal";
import { TasksViewTabs, type TasksView } from "../components/TasksViewTabs";
import { WeekStrip } from "../components/WeekStrip";
import { useBacklog } from "../hooks/useBacklog";
import { useBoardTasks } from "../hooks/useBoardTasks";
import { useScheduleTask } from "../hooks/useScheduleTask";
import { useWeekTasks } from "../hooks/useWeekTasks";
import { formatLocalDate } from "../lib/dates";
import { tasksPageStore, useTasksPageStore } from "../stores/tasksPageStore";
import type { Task } from "../types/api";

function getMonday(d: Date): Date {
  const day = d.getDay();
  const diff = d.getDate() - day + (day === 0 ? -6 : 1);
  return new Date(d.getFullYear(), d.getMonth(), diff);
}

export default function Tasks() {
  const [searchParams, setSearchParams] = useSearchParams();
  const view: TasksView = searchParams.get("view") === "board" ? "board" : "week";
  const isBoard = view === "board";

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
  const [showBoardAdd, setShowBoardAdd] = useState(false);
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
      if (t.scheduled_date && map[t.scheduled_date]) {
        map[t.scheduled_date].push(t);
      }
    }
    return map;
  }, [tasks, days]);

  function scrollToDay(date: string) {
    document
      .getElementById(`day-${date}`)
      ?.scrollIntoView({ behavior: "smooth" });
  }

  function setView(v: TasksView) {
    const next = new URLSearchParams(searchParams);
    if (v === "board") next.set("view", "board");
    else next.delete("view");
    setSearchParams(next, { replace: true });
  }

  const handleDragEnd = useCallback(
    (event: DragEndEvent) => {
      const source = event.active.data.current as
        | Record<string, unknown>
        | undefined;
      const target = event.over?.data.current as
        | Record<string, unknown>
        | undefined;
      if (!source || !target) return;

      const zone = target.zone as string;
      const sourceType = source.type as string;
      const task = source.task as Task;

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
    [schedule, unschedule, reschedule, removeSuggestion],
  );

  useEffect(() => {
    tasksPageStore.register({
      onDragEnd: handleDragEnd,
      openTaskDetail: setDetailTask,
    });
    return () => tasksPageStore.clear();
  }, [handleDragEnd]);

  const weekEnd = new Date(monday);
  weekEnd.setDate(weekEnd.getDate() + 6);
  const headerRange = `${monday.toLocaleDateString("en-US", { month: "short", day: "numeric" })} – ${weekEnd.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" })}`;

  return (
    <div>
      <div className="flex justify-between items-start mb-4">
        <div>
          <h1 className="font-serif text-[26px] font-normal tracking-tight">
            {isBoard ? "Task Board" : "This Week"}
          </h1>
          <p className="text-[13px] text-text-muted mt-1">
            {isBoard ? "All your tasks by status" : headerRange}
          </p>
        </div>
        <button
          onClick={() => {
            if (isBoard) {
              setShowBoardAdd(true);
              return;
            }
            document
              .getElementById(`day-${today}`)
              ?.scrollIntoView({ behavior: "smooth" });
          }}
          className="bg-text-primary text-bg-page px-4 py-2 rounded-[5px] text-xs font-medium"
        >
          + Add
        </button>
      </div>

      <TasksViewTabs value={view} onChange={setView} />

      {isBoard ? (
        <>
          {showBoardAdd && (
            <div className="mb-3">
              <InlineTaskInput
                onCreated={() => {
                  setShowBoardAdd(false);
                  refreshBoard();
                }}
              />
            </div>
          )}
          <TaskBoard
            board={board}
            setBoard={setBoard}
            loading={boardLoading}
            refresh={refreshBoard}
            onOpenDetail={setDetailTask}
          />
        </>
      ) : (
        <>
          <WeekStrip weekStart={monday} tasks={tasks} onDayClick={scrollToDay} />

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
        </>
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
