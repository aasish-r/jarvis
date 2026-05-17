import { useState } from "react";
import type { Goal } from "../types/api";

interface Props {
  goal: Goal;
  isExpanded: boolean;
  onExpand: () => void;
  onCollapse: () => void;
  onSave: (patch: {
    name: string;
    description: string;
    why: string;
  }) => Promise<void>;
}

interface EditFormProps {
  goal: Goal;
  onCollapse: () => void;
  onSave: (patch: {
    name: string;
    description: string;
    why: string;
  }) => Promise<void>;
}

function GoalEditForm({ goal, onCollapse, onSave }: EditFormProps) {
  const [name, setName] = useState(goal.name);
  const [description, setDescription] = useState(goal.description ?? "");
  const [why, setWhy] = useState(goal.why);

  return (
    <div className="bg-bg-card border border-border-focus rounded-lg px-4 py-3.5">
      <input
        value={name}
        onChange={(e) => setName(e.target.value)}
        className="w-full bg-transparent font-serif text-sm font-medium text-text-primary focus:outline-none"
      />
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
      <div className="flex items-center gap-2 mt-2">
        <button
          onClick={async () => {
            if (!name.trim()) return;
            await onSave({
              name: name.trim(),
              description: description.trim(),
              why: why.trim(),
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

  if (isExpanded) {
    return (
      <GoalEditForm
        key={goal.id}
        goal={goal}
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
      <h3 className="font-serif text-sm font-medium text-text-primary mb-1">
        {goal.name}
      </h3>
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
