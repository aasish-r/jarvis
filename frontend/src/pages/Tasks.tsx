import { useMemo, useState } from "react";
import { arrangeWeek } from "../api/tasks";
import { DaySection } from "../components/DaySection";
import { TaskDetailModal } from "../components/TaskDetailModal";
import { WeekStrip } from "../components/WeekStrip";
import { useWeekTasks } from "../hooks/useWeekTasks";
import type { Task } from "../types/api";

function getMonday(d: Date): Date {
  const day = d.getDay();
  const diff = d.getDate() - day + (day === 0 ? -6 : 1);
  return new Date(d.getFullYear(), d.getMonth(), diff);
}

function formatDate(d: Date): string {
  return d.toISOString().split("T")[0];
}

export default function Tasks() {
  const monday = useMemo(() => getMonday(new Date()), []);
  const weekStart = formatDate(monday);
  const { tasks, loading, refresh } = useWeekTasks(weekStart);
  const [detailTask, setDetailTask] = useState<Task | null>(null);
  const [arranging, setArranging] = useState(false);

  const today = formatDate(new Date());

  const days = useMemo(
    () =>
      Array.from({ length: 7 }, (_, i) => {
        const d = new Date(monday);
        d.setDate(d.getDate() + i);
        return formatDate(d);
      }),
    [monday]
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

  async function handleArrange() {
    setArranging(true);
    try {
      await arrangeWeek(weekStart);
      await refresh();
    } finally {
      setArranging(false);
    }
  }

  const weekEnd = new Date(monday);
  weekEnd.setDate(weekEnd.getDate() + 6);
  const headerRange = `${monday.toLocaleDateString("en-US", { month: "short", day: "numeric" })} – ${weekEnd.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" })}`;

  return (
    <div>
      <div className="flex justify-between items-start mb-6">
        <div>
          <h1 className="font-serif text-[26px] font-normal tracking-tight">
            This Week
          </h1>
          <p className="text-[13px] text-text-muted mt-1">{headerRange}</p>
        </div>
        <div className="flex gap-2.5">
          <button
            onClick={handleArrange}
            disabled={arranging}
            className="bg-transparent text-text-muted border border-border-default px-3.5 py-2 rounded-[5px] text-xs hover:bg-bg-chip disabled:opacity-50"
          >
            {arranging ? "Arranging…" : "Arrange my week"}
          </button>
          <button className="bg-text-primary text-bg-page px-4 py-2 rounded-[5px] text-xs font-medium">
            + Add
          </button>
        </div>
      </div>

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
              onUpdate={refresh}
              onOpenDetail={setDetailTask}
            />
          ))
      )}

      {detailTask && (
        <TaskDetailModal
          task={detailTask}
          onClose={() => setDetailTask(null)}
          onUpdate={refresh}
        />
      )}
    </div>
  );
}
