import type { GhostCard } from "../pages/Tasks";
import type { Task } from "../types/api";
import { InlineTaskInput } from "./InlineTaskInput";
import { TaskCard } from "./TaskCard";

interface Props {
  date: string;
  tasks: Task[];
  ghosts?: GhostCard[];
  isToday: boolean;
  onUpdate: () => void;
  onOpenDetail: (task: Task) => void;
  onAcceptGhost?: (ghost: GhostCard) => void;
  onDismissGhost?: (ghost: GhostCard) => void;
}

const WEEKDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

export function DaySection({
  date,
  tasks,
  ghosts = [],
  isToday,
  onUpdate,
  onOpenDetail,
  onAcceptGhost,
  onDismissGhost,
}: Props) {
  const d = new Date(date + "T00:00:00");
  const dayName = WEEKDAYS[d.getDay()];
  const monthName = MONTHS[d.getMonth()];
  const dayNum = d.getDate();
  const taskCount = tasks.length + ghosts.length;

  return (
    <div className="mb-7" id={`day-${date}`}>
      <div className="flex justify-between items-center mb-3">
        <span className="text-[10px] uppercase tracking-wider text-text-dim">
          {dayName}, {monthName} {dayNum}
          {isToday && " — Today"}
        </span>
        <span className="text-[10px] text-text-dim">
          {taskCount} {taskCount === 1 ? "task" : "tasks"}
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
        {ghosts.map((ghost) => (
          <div
            key={`ghost-${ghost.task.id}`}
            className="bg-bg-card border border-dashed border-accent-gold border-l-[3px] rounded-lg p-3 opacity-80"
          >
            <div className="flex items-start gap-3">
              <div className="w-[18px] h-[18px] rounded-full border-[1.5px] border-accent-gold shrink-0 mt-0.5" />
              <div className="flex-1 min-w-0">
                <p className="text-[13px] leading-snug text-text-primary">
                  {ghost.task.title}
                </p>
                <p className="text-[11px] text-text-dim italic mt-1">
                  &ldquo;{ghost.reasoning}&rdquo;
                </p>
                <div className="flex gap-2 mt-2">
                  <button
                    onClick={() => onAcceptGhost?.(ghost)}
                    className="bg-accent-gold text-white px-2.5 py-1 rounded text-[11px] font-medium"
                  >
                    Accept ✓
                  </button>
                  <button
                    onClick={() => onDismissGhost?.(ghost)}
                    className="border border-border-default text-text-muted px-2.5 py-1 rounded text-[11px]"
                  >
                    Dismiss ✕
                  </button>
                </div>
              </div>
              {ghost.suggestedTime && (
                <span className="text-[11px] text-text-dim shrink-0 mt-0.5">
                  {ghost.suggestedTime.slice(0, 5)}
                </span>
              )}
            </div>
          </div>
        ))}
      </div>

      <InlineTaskInput scheduledDate={date} onCreated={onUpdate} />
    </div>
  );
}
