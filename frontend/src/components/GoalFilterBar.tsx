import { useEffect, useRef, useState } from "react";
import { useGoals } from "../hooks/useGoals";
import type { LifeArea } from "../types/api";
import { pillActive, pillIdle } from "./pills";

interface Props {
  value: string | null;
  onChange: (goalId: string | null) => void;
  lifeArea: LifeArea | null;
}

export function GoalFilterBar({ value, onChange, lifeArea }: Props) {
  const { data, isLoading } = useGoals();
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

  const active = data?.filter((g) => g.status !== "completed") ?? [];
  const visibleGoals = active.filter(
    (g) => lifeArea === null || (g.life_area ?? "personal") === lifeArea,
  );
  const selected = value ? visibleGoals.find((g) => g.id === value) : null;
  const triggerLabel = isLoading
    ? "Loading..."
    : selected
      ? selected.name
      : "All goals";

  useEffect(() => {
    if (!data || value === null) return;
    if (!visibleGoals.some((g) => g.id === value)) {
      onChange(null);
    }
  }, [data, onChange, value, visibleGoals]);

  return (
    <div className="flex items-center gap-2 py-1.5 mb-4">
      <div ref={ref} className="relative">
        <button
          type="button"
          aria-label="Filter tasks by goal"
          disabled={isLoading}
          onClick={() => setOpen(!open)}
          className={open ? pillActive : pillIdle}
        >
          {triggerLabel}
        </button>
        {open && (
          <div className="absolute top-full left-0 mt-1 bg-bg-card border border-border-default rounded-lg shadow-floating z-10 py-1 min-w-[120px]">
            <button
              key="__all__"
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
              All goals
            </button>
            {visibleGoals.map((g) => (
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
    </div>
  );
}
