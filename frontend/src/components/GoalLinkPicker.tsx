import { useMemo, useState } from "react";
import type { LifeArea } from "../types/api";
import type { GoalResponse } from "../types/goals";

interface GoalLinkPickerProps {
  goals: GoalResponse[];
  selectedGoalId: string | null;
  onChange: (goalId: string | null) => void;
  readOnly: boolean;
}

const DROPDOWN_CAP = 8;

function lifeAreaLabel(area: LifeArea): string {
  return area === "work" ? "Work" : "Personal";
}

export function GoalLinkPicker({
  goals,
  selectedGoalId,
  onChange,
  readOnly,
}: GoalLinkPickerProps) {
  const [query, setQuery] = useState("");

  const activeGoals = useMemo(
    () => goals.filter((g) => g.status === "active"),
    [goals],
  );

  const selectedGoal = useMemo(
    () => goals.find((g) => g.id === selectedGoalId) ?? null,
    [goals, selectedGoalId],
  );

  const candidates = useMemo(() => {
    const q = query.trim().toLowerCase();
    const filtered = activeGoals.filter((goal) => {
      if (goal.id === selectedGoalId) return false;
      if (!q) return true;
      return goal.name.toLowerCase().includes(q);
    });
    return filtered.slice(0, DROPDOWN_CAP);
  }, [activeGoals, query, selectedGoalId]);

  const removeGoal = () => {
    onChange(null);
  };

  return (
    <div>
      <p className="mb-1 text-tiny font-medium text-text-muted">
        {readOnly ? "Linked goal (from tasks)" : "Link goal"}
      </p>

      {selectedGoal && (
        <div className="mb-1">
          <span
            className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-tiny ${
              readOnly
                ? "bg-bg-chip text-text-primary"
                : "bg-accent-gold/15 text-accent-gold-dark"
            }`}
          >
            <span className="max-w-[160px] truncate">{selectedGoal.name}</span>
            {!readOnly && (
              <button
                type="button"
                onClick={removeGoal}
                className="text-text-dim hover:text-accent-red"
                aria-label={`Unlink ${selectedGoal.name}`}
              >
                ×
              </button>
            )}
          </span>
        </div>
      )}

      {!readOnly && (
        <>
          <input
            type="text"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search goals…"
            className="w-full rounded border border-border-default bg-bg-page px-2 py-1.5 text-xs text-text-primary outline-none focus:border-accent-gold"
            aria-label="Search goals"
          />
          {query.trim() && candidates.length > 0 && (
            <div className="mt-1 max-h-32 overflow-y-auto rounded border border-border-subtle bg-bg-page">
              {candidates.map((goal) => (
                <button
                  key={goal.id}
                  type="button"
                  onClick={() => {
                    onChange(goal.id);
                    setQuery("");
                  }}
                  className="flex w-full items-center gap-2 px-2 py-1 text-left text-label text-text-primary hover:bg-bg-chip"
                >
                  <span className="min-w-0 flex-1 truncate">{goal.name}</span>
                  <span className="shrink-0 rounded px-1 py-0.5 text-micro text-text-dim bg-bg-chip">
                    {lifeAreaLabel(goal.life_area as LifeArea)}
                  </span>
                </button>
              ))}
            </div>
          )}
          {query.trim() && candidates.length === 0 && (
            <p className="mt-1 px-2 py-1 text-label text-text-dim">
              No goals match
            </p>
          )}
        </>
      )}
    </div>
  );
}
