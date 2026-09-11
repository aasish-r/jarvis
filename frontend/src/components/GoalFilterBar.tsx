import { useEffect, useRef, useState } from "react";
import { useGoals } from "../hooks/useGoals";
import type { LifeArea } from "../types/api";
import { MenuItem, Popover } from "../ui";
import { pillActive, pillIdle } from "./pills";

interface Props {
  value: string | null;
  onChange: (goalId: string | null) => void;
  lifeArea: LifeArea | null;
}

export function GoalFilterBar({ value, onChange, lifeArea }: Props) {
  const { data, isLoading } = useGoals();
  const [open, setOpen] = useState(false);
  const anchorRef = useRef<HTMLButtonElement>(null);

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
    <div className="mb-4 flex items-center gap-2 py-1.5">
      <button
        ref={anchorRef}
        type="button"
        aria-label="Filter tasks by goal"
        disabled={isLoading}
        onClick={() => setOpen(!open)}
        className={open ? pillActive : pillIdle}
      >
        {triggerLabel}
      </button>
      <Popover
        open={open}
        onClose={() => setOpen(false)}
        anchorRef={anchorRef}
        width={160}
      >
        <MenuItem
          active={value === null}
          onClick={() => {
            onChange(null);
            setOpen(false);
          }}
        >
          All goals
        </MenuItem>
        {visibleGoals.map((g) => (
          <MenuItem
            key={g.id}
            active={g.id === value}
            onClick={() => {
              onChange(g.id);
              setOpen(false);
            }}
          >
            {g.name}
          </MenuItem>
        ))}
      </Popover>
    </div>
  );
}
