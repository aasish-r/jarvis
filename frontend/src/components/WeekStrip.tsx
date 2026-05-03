import type { Task } from "../types/api";
import { formatLocalDate } from "../lib/dates";

interface Props {
  weekStart: Date;
  tasks: Task[];
  onDayClick: (date: string) => void;
}

const DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export function WeekStrip({ weekStart, tasks, onDayClick }: Props) {
  const today = formatLocalDate(new Date());

  const days = Array.from({ length: 7 }, (_, i) => {
    const d = new Date(weekStart);
    d.setDate(d.getDate() + i);
    return { dateStr: formatLocalDate(d), dayNum: d.getDate() };
  });

  function tasksForDay(dateStr: string) {
    return tasks.filter((t) => t.scheduled_date === dateStr);
  }

  return (
    <div className="flex border-b border-border-default mb-6">
      {days.map(({ dateStr, dayNum }, i) => {
        const dayTasks = tasksForDay(dateStr);
        const isToday = dateStr === today;

        return (
          <button
            key={dateStr}
            onClick={() => onDayClick(dateStr)}
            className={`flex-1 text-center py-2.5 border-b-2 transition-colors ${
              isToday
                ? "text-text-primary font-medium border-accent-gold"
                : "text-text-muted border-transparent hover:text-text-primary"
            }`}
          >
            <span className="block text-[9px] uppercase tracking-wider">
              {DAY_NAMES[i]}
            </span>
            <span className="block text-sm mt-0.5">{dayNum}</span>
            <div className="flex gap-[3px] justify-center mt-1 h-1.5">
              {dayTasks.slice(0, 5).map((t) => (
                <div
                  key={t.id}
                  className={`w-[5px] h-[5px] rounded-full ${
                    t.priority <= 2
                      ? "bg-accent-red"
                      : "bg-accent-gold"
                  }`}
                />
              ))}
            </div>
          </button>
        );
      })}
    </div>
  );
}
