import { useCallback, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { createGoal, updateGoal } from "../api/goals";
import { updateTaskSeries } from "../api/tasks";
import { useGoals } from "../hooks/useGoals";
import { queryKeys } from "../lib/queryKeys";
import { recurrenceEditorInput, taskRepeatPayload } from "../lib/recurrence";
import { CreateGoalForm } from "../components/CreateGoalForm";
import { GoalCard } from "../components/GoalCard";
import { QuickAddModal } from "../components/QuickAddModal";
import { RepeatEditor } from "../components/RepeatEditor";
import { Heading } from "../ui";
import { ViewComponentHost, type GoalListViewItem } from "../viewComponents";
import type { GoalCommitment, GoalResponse } from "../types/goals";
import type { RecurrenceInput } from "../types/recurrence";

/** The habit being edited: its series, its title and the rule the editor shows. */
interface HabitDraft {
  seriesId: string;
  title: string;
  rule: RecurrenceInput;
}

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
  // Habit edit/stop address the series anchor, not an occurrence row, so they
  // work on any day — including a date-set habit on a non-habit day and a quota
  // that has no row at all.
  const [editingHabit, setEditingHabit] = useState<HabitDraft | null>(null);
  const [habitError, setHabitError] = useState<string | null>(null);

  // A task tick or an Assistant write declares its effects; the shared query
  // keys are what make this page reconcile with them instead of going stale.
  // A habit edit/stop is a series write, so it also invalidates the task reads
  // (board, week, quotas) and the Progress calendar that read the same anchor.
  const refresh = useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: queryKeys.goals() });
    void queryClient.invalidateQueries({ queryKey: ["tasks"] });
    void queryClient.invalidateQueries({
      queryKey: queryKeys.progress.transformationCalendar(),
    });
  }, [queryClient]);

  function editHabit(
    _goal: GoalListViewItem,
    commitment: GoalCommitment,
  ): void {
    if (!commitment.repeat) return;
    setHabitError(null);
    setEditingHabit({
      seriesId: commitment.series_id,
      title: commitment.title,
      rule: recurrenceEditorInput(commitment.repeat),
    });
  }

  async function saveHabit(): Promise<void> {
    if (!editingHabit) return;
    setHabitError(null);
    try {
      await updateTaskSeries(
        editingHabit.seriesId,
        taskRepeatPayload(editingHabit.rule),
      );
      setEditingHabit(null);
      refresh();
    } catch {
      setHabitError("Couldn't update that habit. Try again.");
    }
  }

  async function stopHabitSeries(seriesId: string): Promise<void> {
    setHabitError(null);
    try {
      await updateTaskSeries(seriesId, null);
      setEditingHabit(null);
      refresh();
    } catch {
      setHabitError("Couldn't stop that habit. Try again.");
    }
  }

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

      {editingHabit && (
        <div className="mb-6">
          <p className="mb-2 text-tiny font-medium uppercase tracking-label text-text-dim">
            Edit habit · {editingHabit.title}
          </p>
          <RepeatEditor
            value={editingHabit.rule}
            onChange={(rule) =>
              setEditingHabit((draft) => (draft ? { ...draft, rule } : draft))
            }
            onSave={() => void saveHabit()}
            onRemove={() => void stopHabitSeries(editingHabit.seriesId)}
            onCancel={() => setEditingHabit(null)}
            removeHint="Stopping keeps the days you already logged and ends the future ones."
          />
          {habitError && (
            <p role="alert" className="mt-2 text-tiny text-accent-red">
              {habitError}
            </p>
          )}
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
          onEditCommitment={editHabit}
          onStopCommitment={(
            _goal: GoalListViewItem,
            commitment: GoalCommitment,
          ) => void stopHabitSeries(commitment.series_id)}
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
