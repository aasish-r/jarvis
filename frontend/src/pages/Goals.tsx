import { useCallback, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { createGoal, updateGoal } from "../api/goals";
import { updateTaskSeries } from "../api/tasks";
import { useGoals } from "../hooks/useGoals";
import { queryKeys } from "../lib/queryKeys";
import { recurrenceEditorInput, taskRepeatPayload } from "../lib/recurrence";
import { CreateGoalForm } from "../components/CreateGoalForm";
import { GoalCard } from "../components/GoalCard";
import { GoalHistory } from "../components/GoalHistory";
import { GoalProgressNotes } from "../components/GoalProgressNotes";
import { GoalWorkspaceHeader } from "../components/GoalWorkspaceHeader";
import {
  GoalWorkspaceList,
  type WorkspaceGoal,
} from "../components/GoalWorkspaceList";
import { QuickAddModal } from "../components/QuickAddModal";
import { RepeatEditor } from "../components/RepeatEditor";
import { Button, Heading, SectionLabel, useIsWideLayout } from "../ui";
import { CommitmentRow } from "../viewComponents";
import type { GoalCommitment, GoalResponse } from "../types/goals";
import type { RecurrenceInput } from "../types/recurrence";

/** The habit being edited: its series, its title and the rule the editor shows. */
interface HabitDraft {
  seriesId: string;
  title: string;
  rule: RecurrenceInput;
}

/** Direct children by parent id; a goal whose parent is absent is a root. */
function goalTree(goals: WorkspaceGoal[]) {
  const ids = new Set(goals.map((goal) => goal.id));
  const childrenByParentId = new Map<string, WorkspaceGoal[]>();
  const roots: WorkspaceGoal[] = [];
  for (const goal of goals) {
    const parentId = goal.parent_goal_id;
    if (parentId && ids.has(parentId)) {
      const children = childrenByParentId.get(parentId) ?? [];
      children.push(goal);
      childrenByParentId.set(parentId, children);
    } else {
      roots.push(goal);
    }
  }
  return { roots, childrenByParentId };
}

/** The goal and every descendant, parents first (cycle-safe). */
function descendantsOf(
  goalId: string,
  childrenByParentId: Map<string, WorkspaceGoal[]>,
): WorkspaceGoal[] {
  const out: WorkspaceGoal[] = [];
  const seen = new Set<string>([goalId]);
  const stack = [...(childrenByParentId.get(goalId) ?? [])].reverse();
  while (stack.length > 0) {
    const goal = stack.pop() as WorkspaceGoal;
    if (seen.has(goal.id)) continue;
    seen.add(goal.id);
    out.push(goal);
    stack.push(...[...(childrenByParentId.get(goal.id) ?? [])].reverse());
  }
  return out;
}

export function Goals() {
  const queryClient = useQueryClient();
  const goalsQuery = useGoals();
  const goals = useMemo(
    () => (goalsQuery.data ?? []) as WorkspaceGoal[],
    [goalsQuery.data],
  );
  const loading = goalsQuery.isPending;
  const isWide = useIsWideLayout();
  const [searchParams, setSearchParams] = useSearchParams();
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

  const { roots, childrenByParentId } = useMemo(() => goalTree(goals), [goals]);

  // `?goal=<id>` selects any goal; an unknown id falls back to the default, the
  // first active top-level goal (else the first top-level goal).
  const requestedId = searchParams.get("goal");
  const selected =
    goals.find((goal) => goal.id === requestedId) ??
    roots.find((goal) => goal.status === "active") ??
    roots[0] ??
    null;
  const parent = selected?.parent_goal_id
    ? (goals.find((goal) => goal.id === selected.parent_goal_id) ?? null)
    : null;

  function selectGoal(goalId: string) {
    setEditingGoalId(null);
    setEditingHabit(null);
    setSearchParams({ goal: goalId });
  }

  // A task tick or an Assistant write declares its effects; the shared query
  // keys are what make this page reconcile with them instead of going stale.
  // A habit edit/stop is a series write, so it also invalidates the task reads
  // (board, week, quotas) and the goal history that read the same anchor.
  const refresh = useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: queryKeys.goals() });
    void queryClient.invalidateQueries({ queryKey: ["tasks"] });
    void queryClient.invalidateQueries({
      queryKey: queryKeys.progress.goalHistory(),
    });
  }, [queryClient]);

  function editHabit(commitment: GoalCommitment): void {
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

  const editingGoal = goals.find((goal) => goal.id === editingGoalId) ?? null;

  // Habits: the goal's own first, then each sub-goal's under its name.
  const habitGroups = selected
    ? [
        { goal: selected, own: true },
        ...descendantsOf(selected.id, childrenByParentId).map((goal) => ({
          goal,
          own: false,
        })),
      ].filter((group) => (group.goal.commitments ?? []).length > 0)
    : [];

  function renderHabitRow(commitment: GoalCommitment) {
    return (
      <CommitmentRow
        key={commitment.series_id}
        commitment={commitment}
        onEdit={() => editHabit(commitment)}
        onStop={() => void stopHabitSeries(commitment.series_id)}
      />
    );
  }

  const detail = selected && (
    <section
      data-testid="goal-workspace-detail"
      aria-label={selected.name}
      className="min-w-0 space-y-6"
    >
      {editingGoal ? (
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
      ) : (
        <GoalWorkspaceHeader
          goal={selected}
          parent={parent}
          onSelectParent={selectGoal}
          onEdit={setEditingGoalId}
          onActionComplete={refresh}
        />
      )}

      {editingHabit && (
        <div>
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

      <div data-testid="goal-habits">
        <div className="flex items-center justify-between gap-2">
          <SectionLabel>Habits</SectionLabel>
          <Button
            variant="text"
            size="sm"
            data-testid={`goal-add-commitment-${selected.id}`}
            onClick={() => setAddingCommitmentTo(selected.id)}
          >
            + Add a habit
          </Button>
        </div>
        {habitGroups.length === 0 ? (
          <p className="mt-1 text-label italic text-text-dim">
            No habits yet — add a repeating practice and it will count toward
            this goal.
          </p>
        ) : (
          habitGroups.map(({ goal, own }) => (
            <div key={goal.id} data-testid={`habit-group-${goal.id}`}>
              {!own && (
                <p className="mt-2 text-label font-medium text-text-muted">
                  {goal.name}
                </p>
              )}
              <ul className="mt-0.5">
                {(goal.commitments ?? []).map(renderHabitRow)}
              </ul>
            </div>
          ))
        )}
      </div>

      <div>
        <SectionLabel>History</SectionLabel>
        <GoalHistory goalId={selected.id} />
      </div>

      <div>
        <SectionLabel>Progress notes</SectionLabel>
        <GoalProgressNotes goalId={selected.id} />
      </div>
    </section>
  );

  return (
    <div className="mx-auto max-w-[1100px]">
      <div className="mb-6 flex items-center justify-between">
        <Heading variant="hero" as="h1" className="font-normal">
          Goals
        </Heading>
      </div>

      {loading && <p className="text-sm italic text-text-dim">Loading…</p>}

      {!loading && (
        <div
          data-testid="goals-workspace"
          data-layout={isWide ? "columns" : "stacked"}
          className={isWide ? "grid grid-cols-[300px_1fr] gap-8" : "space-y-6"}
        >
          <div className="min-w-0 space-y-4">
            {creating && (
              <CreateGoalForm
                goals={goals}
                onSubmit={handleCreate}
                onCancel={() => setCreating(false)}
              />
            )}
            {goals.length === 0 ? (
              <p className="text-sm italic text-text-dim">No goals to show.</p>
            ) : (
              <GoalWorkspaceList
                goals={goals}
                selectedId={selected?.id ?? null}
                onSelect={selectGoal}
                onNew={() => setCreating(true)}
                creating={creating}
              />
            )}
            {goals.length === 0 && !creating && (
              <Button
                variant="text"
                size="sm"
                onClick={() => setCreating(true)}
              >
                + New goal
              </Button>
            )}
          </div>
          {detail}
        </div>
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
