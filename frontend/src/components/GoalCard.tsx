import { useMemo, useState } from "react";
import { LifeAreaChip } from "./LifeAreaChip";
import type { Goal } from "../types/api";

interface Props {
  goal: Goal;
  parentGoal?: Goal | null;
  allGoals: Goal[];
  isExpanded: boolean;
  onExpand: () => void;
  onCollapse: () => void;
  onSave: (patch: {
    name: string;
    description: string;
    why: string;
    life_area: "work" | "personal";
    parent_goal_id: string | null;
  }) => Promise<void>;
}

interface EditFormProps {
  goal: Goal;
  allGoals: Goal[];
  onCollapse: () => void;
  onSave: (patch: {
    name: string;
    description: string;
    why: string;
    life_area: "work" | "personal";
    parent_goal_id: string | null;
  }) => Promise<void>;
}

function getDescendantIds(
  goalId: string,
  childrenByParentId: Map<string, Goal[]>,
): Set<string> {
  const ids = new Set<string>();
  const stack = childrenByParentId.get(goalId) ?? [];
  while (stack.length > 0) {
    const child = stack.pop()!;
    if (ids.has(child.id)) continue;
    ids.add(child.id);
    const grandchildren = childrenByParentId.get(child.id);
    if (grandchildren) stack.push(...grandchildren);
  }
  return ids;
}

function GoalEditForm({
  goal,
  allGoals,
  onCollapse,
  onSave,
}: EditFormProps) {
  const [name, setName] = useState(goal.name);
  const [description, setDescription] = useState(goal.description ?? "");
  const [why, setWhy] = useState(goal.why);
  const [parentGoalId, setParentGoalId] = useState<string | null>(
    goal.parent_goal_id ?? null,
  );

  const lifeArea = goal.life_area ?? "personal";

  // Memoize eligible parent computation to avoid rebuilding on every keystroke
  const eligibleParents = useMemo(() => {
    const childrenByParentId = new Map<string, Goal[]>();
    for (const g of allGoals) {
      const pid = g.parent_goal_id;
      if (pid) {
        const children = childrenByParentId.get(pid) ?? [];
        children.push(g);
        childrenByParentId.set(pid, children);
      }
    }
    const descendantIds = getDescendantIds(goal.id, childrenByParentId);
    return allGoals.filter(
      (g) =>
        g.status === "active" &&
        g.id !== goal.id &&
        !descendantIds.has(g.id),
    );
  }, [allGoals, goal.id]);

  // Look up from allGoals (not just eligibleParents) so an inactive
  // current parent still displays correctly in the "Sub-goal of" label
  const selectedParentGoal = parentGoalId
    ? allGoals.find((g) => g.id === parentGoalId)
    : null;
  const parentLifeArea = selectedParentGoal?.life_area ?? "personal";
  const isCrossArea = selectedParentGoal && parentLifeArea !== lifeArea;

  return (
    <div className="bg-bg-card border border-border-focus rounded-lg px-4 py-3.5">
      <div className="mb-3 flex items-start justify-between gap-3">
        <div className="min-w-0">
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            className="w-full bg-transparent font-serif text-sm font-medium text-text-primary focus:outline-none"
          />
          {parentGoalId && selectedParentGoal && (
            <p className="mt-1 text-[11px] text-text-dim">
              Sub-goal of {selectedParentGoal.name}
              {isCrossArea && (
                <>
                  {" "}
                  <span className="inline-flex items-center gap-1">
                    · parent area <LifeAreaChip lifeArea={parentLifeArea} />
                  </span>
                </>
              )}
            </p>
          )}
        </div>
        <LifeAreaChip lifeArea={lifeArea} />
      </div>
      <textarea
        value={description}
        onChange={(e) => setDescription(e.target.value)}
        placeholder="Description"
        rows={2}
        className="w-full bg-transparent text-xs text-text-secondary mt-2 resize-none focus:outline-none"
      />
      <textarea
        value={why}
        onChange={(e) => setWhy(e.target.value)}
        placeholder="Why does this matter?"
        rows={2}
        className="w-full bg-transparent text-xs italic text-text-muted leading-relaxed placeholder:text-text-dim placeholder:italic mt-2 border-t border-border-subtle pt-2 resize-none focus:outline-none"
      />
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <label className="block text-[10px] font-medium uppercase tracking-wider text-text-dim">
          Life area
          <select
            aria-label="Life area"
            value={lifeArea}
            className="mt-1 w-full rounded border border-border-default bg-bg-page px-2 py-1.5 text-[12px] text-text-primary outline-none focus:border-accent-gold"
            disabled
          >
            <option value="personal">Personal</option>
            <option value="work">Work</option>
          </select>
        </label>
        <label className="block text-[10px] font-medium uppercase tracking-wider text-text-dim">
          Parent goal
          <select
            aria-label="Parent goal"
            value={parentGoalId ?? ""}
            onChange={(e) => setParentGoalId(e.target.value || null)}
            className="mt-1 w-full rounded border border-border-default bg-bg-page px-2 py-1.5 text-[12px] text-text-primary outline-none focus:border-accent-gold"
          >
            <option value="">None</option>
            {eligibleParents.map((g) => (
              <option key={g.id} value={g.id}>
                {g.name}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="flex items-center gap-2 mt-2">
        <button
          onClick={async () => {
            if (!name.trim()) return;
            await onSave({
              name: name.trim(),
              description: description.trim(),
              why: why.trim(),
              life_area: lifeArea,
              parent_goal_id: parentGoalId,
            });
          }}
          disabled={!name.trim()}
          className="px-3 py-1.5 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md hover:bg-bg-button-primary-hover disabled:opacity-50"
        >
          Save
        </button>
        <button
          onClick={onCollapse}
          className="px-3 py-1.5 text-xs text-text-muted hover:text-text-primary"
        >
          Cancel
        </button>
      </div>
    </div>
  );
}

export function GoalCard({
  goal,
  parentGoal = null,
  allGoals,
  isExpanded,
  onExpand,
  onCollapse,
  onSave,
}: Props) {
  const started = new Date(goal.created_at).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
  });
  const deadline = goal.deadline
    ? new Date(goal.deadline).toLocaleDateString("en-US", {
        month: "short",
        day: "numeric",
      })
    : null;
  const lifeArea = goal.life_area ?? "personal";
  const parentLifeArea = parentGoal?.life_area ?? "personal";
  const isCrossArea = parentGoal && parentLifeArea !== lifeArea;

  if (isExpanded) {
    return (
      <GoalEditForm
        key={goal.id}
        goal={goal}
        allGoals={allGoals}
        onCollapse={onCollapse}
        onSave={onSave}
      />
    );
  }

  return (
    <button
      type="button"
      onClick={onExpand}
      className="w-full text-left bg-bg-card border border-border-default rounded-lg px-4 py-3.5 hover:border-border-focus transition-colors"
    >
      <div className="mb-2 flex items-start justify-between gap-3">
        <h3 className="font-serif text-sm font-medium text-text-primary">
          {goal.name}
        </h3>
        <LifeAreaChip lifeArea={lifeArea} />
      </div>
      {parentGoal && (
        <p className="text-[11px] text-text-dim mb-2">
          Sub-goal of {parentGoal.name}
          {isCrossArea && (
            <>
              {" "}
              <span className="inline-flex items-center gap-1">
                · parent area <LifeAreaChip lifeArea={parentLifeArea} />
              </span>
            </>
          )}
        </p>
      )}
      {goal.description && (
        <p className="text-xs text-text-secondary mb-2">{goal.description}</p>
      )}
      {goal.why ? (
        <p className="text-xs italic text-text-muted mb-2">— {goal.why}</p>
      ) : (
        <p className="text-xs italic text-text-dim mb-2">
          Why does this matter?
        </p>
      )}
      <p className="text-[11px] text-text-dim">
        Started: {started}
        {deadline && <> · Target: {deadline}</>}
      </p>
    </button>
  );
}
