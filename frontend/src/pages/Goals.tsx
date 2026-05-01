import { useCallback, useEffect, useState } from "react";
import { createGoal, listGoals } from "../api/goals";
import { CreateGoalForm } from "../components/CreateGoalForm";
import { GoalCard } from "../components/GoalCard";
import type { Goal } from "../types/api";

export function Goals() {
  const [goals, setGoals] = useState<Goal[]>([]);
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);

  const refresh = useCallback(() => {
    listGoals()
      .then(setGoals)
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  async function handleCreate(text: string) {
    await createGoal({ name: text });
    setCreating(false);
    refresh();
  }

  return (
    <div>
      <div className="flex items-center justify-between mb-8">
        <h1 className="font-serif text-[22px] font-normal text-text-primary leading-[1.2] tracking-tight">
          Goals
        </h1>
        {!creating && (
          <button
            onClick={() => setCreating(true)}
            className="text-xs text-accent-gold hover:underline"
          >
            + New goal
          </button>
        )}
      </div>

      {creating && (
        <div className="mb-6">
          <CreateGoalForm
            onSubmit={handleCreate}
            onCancel={() => setCreating(false)}
          />
        </div>
      )}

      {loading && <p className="text-sm italic text-text-dim">Loading…</p>}

      {!loading && goals.length === 0 && !creating && (
        <p className="text-sm text-text-dim italic">
          No goals yet. What are you working toward?
        </p>
      )}

      <div className="space-y-3">
        {goals.map((goal) => (
          <GoalCard key={goal.id} goal={goal} onClick={() => {}} />
        ))}
      </div>
    </div>
  );
}
