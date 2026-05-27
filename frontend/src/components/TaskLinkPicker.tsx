import { useMemo, useState } from "react";
import type { PlannerTaskSummary } from "../types/api";

interface TaskLinkPickerProps {
  tasks: PlannerTaskSummary[];
  selectedIds: string[];
  onChange: (ids: string[]) => void;
  otherLinkedIds?: Set<string>;
}

const DROPDOWN_CAP = 6;

function rank(task: PlannerTaskSummary): number {
  return task.priority;
}

export function TaskLinkPicker({
  tasks,
  selectedIds,
  onChange,
  otherLinkedIds,
}: TaskLinkPickerProps) {
  const [query, setQuery] = useState("");

  const selectedSet = useMemo(() => new Set(selectedIds), [selectedIds]);

  const candidates = useMemo(() => {
    const q = query.trim().toLowerCase();
    const filtered = tasks.filter((task) => {
      if (selectedSet.has(task.id)) return false;
      if (!q) return true;
      return task.title.toLowerCase().includes(q);
    });
    filtered.sort((a, b) => rank(a) - rank(b));
    return filtered.slice(0, DROPDOWN_CAP);
  }, [tasks, query, selectedSet]);

  const addTask = (id: string) => {
    onChange([...selectedIds, id]);
    setQuery("");
  };

  return (
    <div>
      <p className="mb-1 text-[10px] font-medium text-text-muted">Link tasks</p>

      <input
        type="text"
        value={query}
        onChange={(event) => setQuery(event.target.value)}
        placeholder="Search tasks…"
        className="w-full rounded border border-border-default bg-bg-page px-2 py-1.5 text-[12px] text-text-primary outline-none focus:border-accent-gold"
        aria-label="Search tasks"
      />

      <div className="mt-1 max-h-32 overflow-y-auto rounded border border-border-subtle bg-bg-page">
        {candidates.length === 0 ? (
          <p className="px-2 py-1.5 text-[11px] text-text-dim">No tasks match</p>
        ) : (
          candidates.map((task) => {
            const linkedElsewhere = otherLinkedIds?.has(task.id) ?? false;
            return (
              <button
                key={task.id}
                type="button"
                onClick={() => addTask(task.id)}
                className="flex w-full items-center gap-2 px-2 py-1 text-left text-[11px] text-text-primary hover:bg-bg-chip"
              >
                <span className="min-w-0 flex-1 truncate">{task.title}</span>
                {linkedElsewhere && (
                  <span className="shrink-0 text-[9px] text-text-dim">
                    linked elsewhere
                  </span>
                )}
              </button>
            );
          })
        )}
      </div>
    </div>
  );
}
