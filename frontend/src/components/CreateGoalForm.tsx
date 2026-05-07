import { useState } from "react";

interface Props {
  onSubmit: (data: { name: string; why: string }) => void;
  onCancel: () => void;
}

export function CreateGoalForm({ onSubmit, onCancel }: Props) {
  const [name, setName] = useState("");
  const [why, setWhy] = useState("");

  function submit() {
    if (!name.trim()) return;
    onSubmit({ name: name.trim(), why: why.trim() });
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
