import { useCallback, useEffect, useState } from "react";
import { createGoal, listGoals, updateGoal } from "../api/goals";
import { CreateGoalForm } from "../components/CreateGoalForm";
import { GoalCard } from "../components/GoalCard";
import { Heading } from "../ui";
import {
  getViewComponent,
  GoalListView,
  type GoalListViewItem,
} from "../viewComponents";
import type { GoalResponse } from "../types/goals";

function toViewItem(goal: GoalResponse): GoalListViewItem {
  return {
    id: goal.id,
    name: goal.name,
    description: goal.description ?? undefined,
    why: goal.why,
    category: goal.category ?? undefined,
    life_area: goal.life_area,
    parent_goal_id: goal.parent_goal_id,
    status: goal.status,
    current_value: goal.current_value ?? undefined,
    target_value: goal.target_value,
    target_unit: goal.unit,
    deadline: goal.deadline,
  };
}

export function Goals() {
  const [goals, setGoals] = useState<GoalResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [editingGoalId, setEditingGoalId] = useState<string | null>(null);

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

  // The Workspace composes the registered `goals.list` View Component so the
  // Pane and the Workspace share one list implementation; the heavy create and
  // edit forms stay here.
  const listDef = getViewComponent("goals.list");
  const editingGoal = goals.find((goal) => goal.id === editingGoalId) ?? null;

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

      {editingGoal && (
        <div className="mb-6">
          <GoalCard
            goal={editingGoal}
            allGoals={goals}
            isExpanded
            onExpand={() => {}}
            onCollapse={() => setEditingGoalId(null)}
            onSave={async (patch) => {
              await updateGoal(editingGoal.id, patch);
              setEditingGoalId(null);
              refresh();
            }}
          />
        </div>
      )}

      {loading && <p className="text-sm italic text-text-dim">Loading…</p>}

      {!loading && (
        <GoalListView
          payload={{ goals: goals.map(toViewItem) }}
          componentId={listDef?.id}
          actions={listDef?.actions}
          nested
          onEdit={(goal) => setEditingGoalId(goal.id)}
          onActionComplete={refresh}
        />
      )}
    </div>
  );
}
