import { useEffect, useState } from "react";
import type { Goal, LifeArea } from "../types/api";

interface Props {
  goals?: Goal[];
  onSubmit: (data: {
    name: string;
    why: string;
    life_area: LifeArea;
    parent_goal_id: string | null;
  }) => void;
  onCancel: () => void;
}

export function CreateGoalForm({
  goals = [],
  onSubmit,
  onCancel,
}: Props) {
  const [name, setName] = useState("");
  const [why, setWhy] = useState("");
  const [lifeArea, setLifeArea] = useState<LifeArea>("personal");
  const [parentGoalId, setParentGoalId] = useState<string | null>(null);
  const [lifeAreaTouched, setLifeAreaTouched] = useState(false);

  const parentGoals = goals.filter(
    (goal) => goal.status !== "completed" && !goal.parent_goal_id,
  );
  const selectedParent = parentGoals.find((goal) => goal.id === parentGoalId);

  useEffect(() => {
    if (!selectedParent || lifeAreaTouched) return;
    setLifeArea(selectedParent.life_area ?? "personal");
  }, [lifeAreaTouched, selectedParent]);

  function submit() {
    if (!name.trim()) return;
    onSubmit({
      name: name.trim(),
      why: why.trim(),
      life_area: lifeArea,
      parent_goal_id: parentGoalId,
    });
  }

  function handleKeyDown(e: React.KeyboardEvent) {
    if (e.key === "Escape") onCancel();
  }

  return (
    <div className="bg-bg-card border border-border-focus rounded-lg px-4 py-3">
      <textarea
        value={name}
        onChange={(e) => setName(e.target.value)}
        onKeyDown={handleKeyDown}
        placeholder="What are you working toward?"
        autoFocus
        rows={2}
        className="w-full bg-transparent font-serif text-sm text-text-secondary leading-relaxed placeholder:text-text-dim placeholder:italic resize-none focus:outline-none"
      />
      <textarea
        value={why}
        onChange={(e) => setWhy(e.target.value)}
        onKeyDown={handleKeyDown}
        placeholder="Why does this matter?"
        rows={2}
        className="w-full bg-transparent font-serif text-sm text-text-muted leading-relaxed placeholder:text-text-dim placeholder:italic resize-none focus:outline-none mt-2 border-t border-border-subtle pt-2"
      />
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <label className="block text-[10px] font-medium uppercase tracking-wider text-text-dim">
          Life area
          <select
            aria-label="Life area"
            value={lifeArea}
            onChange={(e) => {
              setLifeArea(e.target.value as LifeArea);
              setLifeAreaTouched(true);
            }}
            className="mt-1 w-full rounded border border-border-default bg-bg-page px-2 py-1.5 text-[12px] text-text-primary outline-none focus:border-accent-gold"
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
            onChange={(e) => {
              const nextParentId = e.target.value || null;
              setParentGoalId(nextParentId);
              if (!nextParentId && !lifeAreaTouched) setLifeArea("personal");
            }}
            className="mt-1 w-full rounded border border-border-default bg-bg-page px-2 py-1.5 text-[12px] text-text-primary outline-none focus:border-accent-gold"
          >
            <option value="">None</option>
            {parentGoals.map((goal) => (
              <option key={goal.id} value={goal.id}>
                {goal.name}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="flex items-center gap-2 mt-2">
        <button
          onClick={submit}
          disabled={!name.trim()}
          className="px-3 py-1.5 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md hover:bg-bg-button-primary-hover disabled:opacity-50"
        >
          Create goal
        </button>
        <button
          onClick={onCancel}
          className="px-3 py-1.5 text-xs text-text-muted hover:text-text-primary"
        >
          Cancel
        </button>
      </div>
    </div>
  );
}
