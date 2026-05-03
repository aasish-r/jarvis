import { useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { arrangeWeek, scheduleTask } from "../api/tasks";
import { DaySection } from "../components/DaySection";
import { InlineTaskInput } from "../components/InlineTaskInput";
import { TaskBoard } from "../components/TaskBoard";
import { TaskDetailModal } from "../components/TaskDetailModal";
import { TasksViewTabs, type TasksView } from "../components/TasksViewTabs";
import { WeekStrip } from "../components/WeekStrip";
import { useBacklog } from "../hooks/useBacklog";
import { useBoardTasks } from "../hooks/useBoardTasks";
import { useWeekTasks } from "../hooks/useWeekTasks";
import { formatLocalDate } from "../lib/dates";
import type { ArrangementItem, Task } from "../types/api";

function getMonday(d: Date): Date {
  const day = d.getDay();
  const diff = d.getDate() - day + (day === 0 ? -6 : 1);
  return new Date(d.getFullYear(), d.getMonth(), diff);
}

const formatDate = formatLocalDate;

interface GhostCard {
  task: Task;
  reasoning: string;
  suggestedTime: string | null;
}

export default function Tasks() {
  const [searchParams, setSearchParams] = useSearchParams();
  const view: TasksView = searchParams.get("view") === "board" ? "board" : "week";

  const monday = useMemo(() => getMonday(new Date()), []);
  const weekStart = formatDate(monday);
  const { tasks, loading, refresh } = useWeekTasks(weekStart);
  const { tasks: backlog, refresh: refreshBacklog } = useBacklog();
  const {
    board,
    setBoard,
    loading: boardLoading,
    refresh: refreshBoard,
  } = useBoardTasks();
  const [detailTask, setDetailTask] = useState<Task | null>(null);
  const [arranging, setArranging] = useState(false);
  const [ghostsByDay, setGhostsByDay] = useState<Record<string, GhostCard[]>>({});
  const [showBoardAdd, setShowBoardAdd] = useState(false);

  const today = formatDate(new Date());

  const days = useMemo(
    () =>
      Array.from({ length: 7 }, (_, i) => {
        const d = new Date(monday);
        d.setDate(d.getDate() + i);
        return formatDate(d);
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
    document.getElementById(`day-${date}`)?.scrollIntoView({ behavior: "smooth" });
  }

  function refreshAll() {
    return Promise.all([refresh(), refreshBacklog()]);
  }

  function setView(v: TasksView) {
    const next = new URLSearchParams(searchParams);
    if (v === "board") next.set("view", "board");
    else next.delete("view");
    setSearchParams(next, { replace: true });
  }

  async function handleArrange() {
    setArranging(true);
    try {
      const response = await arrangeWeek(weekStart);
      const byId = new Map(backlog.map((t) => [t.id, t]));
      const grouped: Record<string, GhostCard[]> = {};
      for (const a of response.arrangements as ArrangementItem[]) {
        const task = byId.get(a.task_id);
        if (!task) continue;
        if (!grouped[a.suggested_date]) grouped[a.suggested_date] = [];
        grouped[a.suggested_date].push({
          task,
          reasoning: a.reasoning,
          suggestedTime: a.suggested_time,
        });
      }
      setGhostsByDay(grouped);
    } finally {
      setArranging(false);
    }
  }

  async function acceptGhost(ghost: GhostCard, date: string) {
    await scheduleTask(ghost.task.id, date, ghost.suggestedTime ?? undefined);
    setGhostsByDay((prev) => {
      const next = { ...prev };
      next[date] = (next[date] ?? []).filter((g) => g.task.id !== ghost.task.id);
      if (next[date].length === 0) delete next[date];
      return next;
    });
    await refreshAll();
  }

  function dismissGhost(ghost: GhostCard, date: string) {
    setGhostsByDay((prev) => {
      const next = { ...prev };
      next[date] = (next[date] ?? []).filter((g) => g.task.id !== ghost.task.id);
      if (next[date].length === 0) delete next[date];
      return next;
    });
  }

  async function acceptAllGhosts() {
    const entries = Object.entries(ghostsByDay);
    for (const [date, ghosts] of entries) {
      for (const g of ghosts) {
        await scheduleTask(g.task.id, date, g.suggestedTime ?? undefined);
      }
    }
    setGhostsByDay({});
    await refreshAll();
  }

  const weekEnd = new Date(monday);
  weekEnd.setDate(weekEnd.getDate() + 6);
  const headerRange = `${monday.toLocaleDateString("en-US", { month: "short", day: "numeric" })} – ${weekEnd.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" })}`;

  const hasGhosts = Object.keys(ghostsByDay).length > 0;
  const isBoard = view === "board";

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
        <div className="flex gap-2.5">
          {!isBoard && (
            <button
              onClick={handleArrange}
              disabled={arranging}
              className="bg-transparent text-text-muted border border-border-default px-3.5 py-2 rounded-[5px] text-xs hover:bg-bg-chip disabled:opacity-50"
            >
              {arranging ? "Arranging…" : "Arrange my week"}
            </button>
          )}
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
          {hasGhosts && (
            <div className="mb-4 flex justify-end">
              <button
                onClick={acceptAllGhosts}
                className="bg-accent-gold text-white px-3 py-1.5 rounded text-xs font-medium"
              >
                Accept all
              </button>
            </div>
          )}

          <WeekStrip weekStart={monday} tasks={tasks} onDayClick={scrollToDay} />

          {loading ? (
            <p className="text-text-dim text-sm italic">Loading tasks…</p>
          ) : (
            days
              .filter(
                (d) =>
                  (tasksByDay[d]?.length ?? 0) > 0 ||
                  (ghostsByDay[d]?.length ?? 0) > 0 ||
                  d >= today,
              )
              .map((d) => (
                <DaySection
                  key={d}
                  date={d}
                  tasks={tasksByDay[d] ?? []}
                  ghosts={ghostsByDay[d] ?? []}
                  isToday={d === today}
                  onUpdate={refreshAll}
                  onOpenDetail={setDetailTask}
                  onAcceptGhost={(g) => acceptGhost(g, d)}
                  onDismissGhost={(g) => dismissGhost(g, d)}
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
            refreshAll();
            refreshBoard();
          }}
        />
      )}
    </div>
  );
}

export type { GhostCard };
