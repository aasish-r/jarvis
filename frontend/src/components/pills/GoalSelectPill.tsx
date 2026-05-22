import { useEffect, useRef, useState } from "react";
import type { Goal } from "../../types/api";
import { pillActive, pillIdle } from "./pillTokens";

export function GoalSelectPill({
  goals,
  value,
  onChange,
  placeholder = "goal",
}: {
  goals: Goal[];
  value: string | null;
  onChange: (id: string | null) => void;
  placeholder?: string;
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    function close(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node))
        setOpen(false);
    }
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);

  const selected = value ? goals.find((g) => g.id === value) : null;
  const triggerLabel = selected ? selected.name : placeholder;

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        aria-label="Select goal"
        onClick={() => setOpen(!open)}
        className={open ? pillActive : pillIdle}
      >
        {triggerLabel}
      </button>
      {open && (
        <div className="absolute top-full left-0 mt-1 bg-bg-card border border-border-default rounded-lg shadow-floating z-10 py-1 min-w-[120px]">
          <button
            key="__none__"
            type="button"
            onClick={() => {
              onChange(null);
              setOpen(false);
            }}
            className={`block w-full text-left px-3 py-1.5 text-[11px] hover:bg-bg-chip ${
              value === null
                ? "text-text-primary font-medium"
                : "text-text-muted"
            }`}
          >
            None
          </button>
          {goals.map((g) => (
            <button
              key={g.id}
              type="button"
              onClick={() => {
                onChange(g.id);
                setOpen(false);
              }}
              className={`block w-full text-left px-3 py-1.5 text-[11px] hover:bg-bg-chip ${
                g.id === value
                  ? "text-text-primary font-medium"
                  : "text-text-muted"
              }`}
            >
              {g.name}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
