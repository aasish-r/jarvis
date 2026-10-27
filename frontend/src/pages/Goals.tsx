import { useCallback, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { createGoal, updateGoal } from "../api/goals";
import { useGoals } from "../hooks/useGoals";
import { queryKeys } from "../lib/queryKeys";
import { CreateGoalForm } from "../components/CreateGoalForm";
import { GoalCard } from "../components/GoalCard";
import { QuickAddModal } from "../components/QuickAddModal";
import { Heading } from "../ui";
import { ViewComponentHost, type GoalListViewItem } from "../viewComponents";
import type { GoalCommitment, GoalResponse } from "../types/goals";

/**
 * The REST list carries the additive commitments read (#263) even though the
 * shared `GoalResponse` still describes the single-goal shape.
 */
type GoalWithCommitments = GoalResponse & { commitments?: GoalCommitment[] };

function toViewItem(goal: GoalWithCommitments): GoalListViewItem {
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
    commitments: goal.commitments,
  };
}

export function Goals() {
  const queryClient = useQueryClient();
  const goalsQuery = useGoals();
  const goals = (goalsQuery.data ?? []) as GoalWithCommitments[];
  const loading = goalsQuery.isPending;
  const [creating, setCreating] = useState(false);
  const [editingGoalId, setEditingGoalId] = useState<string | null>(null);
  const [addingCommitmentTo, setAddingCommitmentTo] = useState<string | null>(
    null,
  );

  // A task tick or an Assistant write declares its effects; the shared query
  // key is what makes this page reconcile with them instead of going stale.
  const refresh = useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: queryKeys.goals() });
  }, [queryClient]);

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
        <ViewComponentHost
          form="workspace"
          componentId="goals.list"
          payload={{ goals: goals.map(toViewItem) }}
          nested
          onEdit={(goal: GoalListViewItem) => setEditingGoalId(goal.id)}
          onAddCommitment={(goal: GoalListViewItem) =>
            setAddingCommitmentTo(goal.id)
          }
          onActionComplete={refresh}
        />
      )}

      {addingCommitmentTo && (
        <QuickAddModal
          mode="habit"
          initialGoalId={addingCommitmentTo}
          onClose={() => setAddingCommitmentTo(null)}
          onCreated={() => {
            setAddingCommitmentTo(null);
            refresh();
          }}
        />
      )}
    </div>
  );
}
