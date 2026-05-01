import type { Goal } from "../types/api";

interface Props {
  goal: Goal;
  onClick: () => void;
}

export function GoalCard({ goal, onClick }: Props) {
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

  return (
    <button
      onClick={onClick}
      className="w-full text-left bg-bg-card border border-border-default rounded-lg px-4 py-3.5 hover:border-border-focus transition-colors"
    >
      <h3 className="font-serif text-sm font-medium text-text-primary mb-1">
        {goal.name}
      </h3>
      {goal.description && (
        <p className="text-xs text-text-secondary mb-2">{goal.description}</p>
      )}
      <p className="text-[11px] text-text-dim">
        Started: {started}
        {deadline && <> · Target: {deadline}</>}
      </p>
    </button>
  );
}
