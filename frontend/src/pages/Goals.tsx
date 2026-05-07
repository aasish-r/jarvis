import { useCallback, useEffect, useState } from "react";
import { createGoal, listGoals, updateGoal } from "../api/goals";
import api from "../api/client";
import { CreateGoalForm } from "../components/CreateGoalForm";
import { GoalCard } from "../components/GoalCard";
import type { Goal } from "../types/api";

async function updateGoalStatus(
  goalId: string,
  status: "active" | "inactive" | "completed",
) {
  await api.patch(`/goals/${goalId}/status`, { status });
}

export function Goals() {
  const [goals, setGoals] = useState<Goal[]>([]);
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [expandedGoalId, setExpandedGoalId] = useState<string | null>(null);

  const refresh = useCallback(() => {
    listGoals()
      .then(setGoals)
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  async function handleCreate({ name, why }: { name: string; why: string }) {
    await createGoal({ name, why });
    setCreating(false);
    refresh();
  }

  const activeGoals = goals.filter((g) => g.status === "active");
  const inactiveGoals = goals.filter((g) => g.status === "inactive");

  return (
    <div className="max-w-[640px] mx-auto">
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
        {activeGoals.map((goal) => (
          <div key={goal.id} className="group relative">
            <GoalCard
              goal={goal}
              isExpanded={expandedGoalId === goal.id}
              onExpand={() => setExpandedGoalId(goal.id)}
              onCollapse={() => setExpandedGoalId(null)}
              onSave={async (patch) => {
                await updateGoal(goal.id, patch);
                setExpandedGoalId(null);
                refresh();
              }}
            />
            {expandedGoalId !== goal.id && (
              <button
                onClick={async () => {
                  await updateGoalStatus(goal.id, "inactive");
                  refresh();
                }}
                className="absolute top-3 right-3 opacity-0 group-hover:opacity-100 text-[9px] text-text-dim hover:text-text-primary transition-opacity px-2 py-1 rounded border border-border-default bg-bg-card"
              >
                Deactivate
              </button>
            )}
          </div>
        ))}
      </div>

      {inactiveGoals.length > 0 && (
        <div className="mt-8 pt-6 border-t border-border-subtle">
          <p className="text-[10px] uppercase tracking-wider text-text-dim mb-3">
            Inactive
          </p>
          <div className="flex flex-wrap gap-2">
            {inactiveGoals.map((g) => (
              <button
                key={g.id}
                onClick={async () => {
                  await updateGoalStatus(g.id, "active");
                  refresh();
                }}
                className="text-xs text-text-muted px-3 py-1.5 rounded-full border border-border-default hover:border-accent-gold hover:text-accent-gold transition-colors"
              >
                {g.name}
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
