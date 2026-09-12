import { useRef, useState } from "react";
import type { GoalResponse } from "../../types/goals";
import { MenuItem, Popover } from "../../ui";
import { pillActive, pillIdle } from "./pillTokens";

export function GoalSelectPill({
  goals,
  value,
  onChange,
  placeholder = "goal",
}: {
  goals: GoalResponse[];
  value: string | null;
  onChange: (id: string | null) => void;
  placeholder?: string;
}) {
  const [open, setOpen] = useState(false);
  const anchorRef = useRef<HTMLButtonElement>(null);

  const selected = value ? goals.find((g) => g.id === value) : null;
  const triggerLabel = selected ? selected.name : placeholder;

  return (
    <>
      <button
        ref={anchorRef}
        type="button"
        aria-label="Select goal"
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
          None
        </MenuItem>
        {goals.map((g) => (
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
    </>
  );
}
