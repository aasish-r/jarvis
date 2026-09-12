import { formatLocalDate } from "../lib/dates";
import type { TaskResponse } from "../types/tasks";

interface Props {
  tasks: TaskResponse[];
  loading: boolean;
  onClose: () => void;
  onTaskClick: (task: TaskResponse) => void;
}

export function BacklogPanel({ tasks, loading, onClose, onTaskClick }: Props) {
  const today = formatLocalDate(new Date());
  const overdue = tasks.filter(
    (t) =>
      t.status === "scheduled" && t.scheduled_date && t.scheduled_date < today,
  );
  const unscheduled = tasks.filter((t) => t.status === "confirmed");

  return (
    <div className="flex flex-col h-full">
      <div className="flex justify-between items-center px-6 py-4 border-b border-border-subtle">
        <h2 className="font-serif text-lg font-normal">Backlog</h2>
        <button
          onClick={onClose}
          className="text-text-dim hover:text-text-primary text-lg"
        >
          ✕
        </button>
      </div>

      <div className="flex-1 overflow-y-auto px-6 py-4">
        {loading ? (
          <p className="text-xs text-text-dim italic">Loading…</p>
        ) : (
          <>
            {overdue.length > 0 && (
              <>
                <p className="text-micro uppercase tracking-wider text-text-dim mb-2">
                  Overdue ({overdue.length})
                </p>
                {overdue.map((t) => (
                  <button
                    key={t.id}
                    onClick={() => onTaskClick(t)}
                    className="w-full text-left p-2.5 border border-border-default border-l-[3px] border-l-accent-red rounded-md mb-1.5 hover:border-border-focus transition-colors"
                  >
                    <p className="text-xs text-text-primary">{t.title}</p>
                    <p className="text-micro text-accent-red mt-0.5">
                      due {t.scheduled_date}
                    </p>
                  </button>
                ))}
              </>
            )}

            {unscheduled.length > 0 && (
              <>
                <p className="text-micro uppercase tracking-wider text-text-dim mb-2 mt-4">
                  Unscheduled ({unscheduled.length})
                </p>
                {unscheduled.map((t) => (
                  <button
                    key={t.id}
                    onClick={() => onTaskClick(t)}
                    className="w-full text-left p-2.5 border border-border-default rounded-md mb-1.5 hover:border-border-focus transition-colors"
                  >
                    <p className="text-xs text-text-primary">{t.title}</p>
                    <div className="flex gap-1.5 mt-1">
                      {t.goal_id && (
                        <span className="text-micro px-1.5 py-0.5 rounded-lg bg-accent-gold-pale text-accent-gold">
                          ↳ goal
                        </span>
                      )}
                      <span className="text-micro px-1.5 py-0.5 rounded-lg bg-bg-chip text-text-muted">
                        P{t.priority}
                      </span>
                    </div>
                  </button>
                ))}
              </>
            )}

            {overdue.length === 0 && unscheduled.length === 0 && (
              <p className="text-xs text-text-dim italic">Backlog is empty.</p>
            )}
          </>
        )}
      </div>
    </div>
  );
}
