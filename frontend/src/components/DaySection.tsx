import type { Task } from "../types/api";
import { InlineTaskInput } from "./InlineTaskInput";
import { TaskCard } from "./TaskCard";

interface Props {
  date: string;
  tasks: Task[];
  isToday: boolean;
  onUpdate: () => void;
  onOpenDetail: (task: Task) => void;
}

const WEEKDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

export function DaySection({ date, tasks, isToday, onUpdate, onOpenDetail }: Props) {
  const d = new Date(date + "T00:00:00");
  const dayName = WEEKDAYS[d.getDay()];
  const monthName = MONTHS[d.getMonth()];
  const dayNum = d.getDate();

  return (
    <div className="mb-7" id={`day-${date}`}>
      <div className="flex justify-between items-center mb-3">
        <span className="text-[10px] uppercase tracking-wider text-text-dim">
          {dayName}, {monthName} {dayNum}
          {isToday && " — Today"}
        </span>
        <span className="text-[10px] text-text-dim">
          {tasks.length} {tasks.length === 1 ? "task" : "tasks"}
        </span>
      </div>

      <div className="space-y-2">
        {tasks.map((task) => (
          <TaskCard
            key={task.id}
            task={task}
            onUpdate={onUpdate}
            onOpenDetail={onOpenDetail}
          />
        ))}
      </div>

      <InlineTaskInput scheduledDate={date} onCreated={onUpdate} />
    </div>
  );
}
