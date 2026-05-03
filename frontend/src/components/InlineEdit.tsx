import { useEffect, useRef, useState } from "react";

interface Props {
  value: string;
  onSave: (value: string) => void;
  className?: string;
}

export function InlineEdit({ value, onSave, className = "" }: Props) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(value);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (editing) inputRef.current?.focus();
  }, [editing]);

  function handleKeyDown(e: React.KeyboardEvent) {
    if (e.key === "Enter") {
      e.preventDefault();
      if (draft.trim() && draft !== value) {
        onSave(draft.trim());
      }
      setEditing(false);
    }
    if (e.key === "Escape") {
      setDraft(value);
      setEditing(false);
    }
  }

  if (!editing) {
    return (
      <button
        onClick={() => setEditing(true)}
        className={`text-left w-full cursor-text ${className}`}
      >
        {value}
      </button>
    );
  }

  return (
    <div>
      <input
        ref={inputRef}
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={handleKeyDown}
        onBlur={() => {
          setDraft(value);
          setEditing(false);
        }}
        className="w-full bg-bg-edit border border-dashed border-border-focus rounded-sm px-2 py-1 text-sm text-text-primary focus:outline-none"
        aria-live="polite"
      />
      <p className="text-[10px] italic text-text-dim mt-1">
        Enter to save · Esc to cancel
      </p>
    </div>
  );
}
