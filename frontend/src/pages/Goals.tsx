import { useCallback, useEffect, useState } from "react";
import { createGoal, listGoals, updateGoal } from "../api/goals";
import api from "../api/client";
import { CreateGoalForm } from "../components/CreateGoalForm";
import { GoalCard } from "../components/GoalCard";
import { Heading } from "../ui";
import type { GoalResponse } from "../types/goals";

async function updateGoalStatus(
  goalId: string,
  status: "active" | "inactive" | "completed",
) {
  await api.patch(`/goals/${goalId}/status`, { status });
}

function buildGoalTree(goals: GoalResponse[]) {
  const byId = new Map(goals.map((goal) => [goal.id, goal]));
  const childrenByParentId = new Map<string, GoalResponse[]>();

  for (const goal of goals) {
    const parentId = goal.parent_goal_id;
    if (!parentId || !byId.has(parentId)) continue;
    const children = childrenByParentId.get(parentId) ?? [];
    children.push(goal);
    childrenByParentId.set(parentId, children);
  }

  const roots = goals.filter((goal) => {
    const parentId = goal.parent_goal_id;
    return !parentId || !byId.has(parentId);
  });

  return { roots, childrenByParentId };
}

export function Goals() {
  const [goals, setGoals] = useState<GoalResponse[]>([]);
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

  async function handleCreate({
    name,
    why,
    life_area,
    parent_goal_id,
  }: {
    name: string;
    why: string;
    life_area: GoalResponse["life_area"];
    parent_goal_id: string | null;
  }) {
    await createGoal({ name, why, life_area, parent_goal_id });
    setCreating(false);
    refresh();
  }

  const activeGoals = goals.filter((g) => g.status === "active");
  const inactiveGoals = goals.filter((g) => g.status === "inactive");
  const activeTree = buildGoalTree(activeGoals);

  function renderGoalThread(goal: GoalResponse, parentGoal: GoalResponse | null = null) {
    return (
      <div
        key={goal.id}
        className={
          parentGoal
            ? "group relative ml-4 border-l border-border-subtle pl-3"
            : "group relative"
        }
      >
        <GoalCard
          goal={goal}
          parentGoal={parentGoal}
          allGoals={goals}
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
              await updateGoalStatus(
                goal.id,
                goal.status === "active" ? "inactive" : "active",
              );
              refresh();
            }}
            className="absolute top-3 right-3 opacity-0 group-hover:opacity-100 text-micro text-text-dim hover:text-text-primary transition-opacity px-2 py-1 rounded border border-border-default bg-bg-card"
          >
            {goal.status === "active" ? "Deactivate" : "Reactivate"}
          </button>
        )}
        {(activeTree.childrenByParentId.get(goal.id) ?? []).length > 0 && (
          <div className="mt-3 space-y-3">
            {(activeTree.childrenByParentId.get(goal.id) ?? []).map((child) =>
              renderGoalThread(child, goal),
            )}
          </div>
        )}
      </div>
    );
  }

  return (
    <div className="max-w-[640px] mx-auto">
      <div className="flex items-center justify-between mb-8">
        <Heading variant="hero" as="h1" className="font-normal">
          Goals
        </Heading>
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
            goals={goals}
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
        {activeTree.roots.map((goal) => renderGoalThread(goal))}
      </div>

      {inactiveGoals.length > 0 && (
        <div className="mt-8 pt-6 border-t border-border-subtle">
          <p className="text-tiny uppercase tracking-wider text-text-dim mb-3">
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
