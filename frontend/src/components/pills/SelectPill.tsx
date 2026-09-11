import { useRef, useState } from "react";
import { MenuItem, Popover } from "../../ui";
import { pillActive, pillIdle } from "./pillTokens";

export function SelectPill<T extends string>({
  value,
  options,
  format,
  onChange,
}: {
  value: T | null;
  options: readonly T[];
  format: (v: T) => string;
  onChange: (v: T) => void;
}) {
  const [open, setOpen] = useState(false);
  const anchorRef = useRef<HTMLButtonElement>(null);

  return (
    <>
      <button
        ref={anchorRef}
        type="button"
        onClick={() => setOpen(!open)}
        className={open ? pillActive : pillIdle}
      >
        {value ? format(value) : "—"}
      </button>
      <Popover
        open={open}
        onClose={() => setOpen(false)}
        anchorRef={anchorRef}
        width={160}
      >
        {options.map((opt) => (
          <MenuItem
            key={opt}
            active={opt === value}
            onClick={() => {
              onChange(opt);
              setOpen(false);
            }}
          >
            {format(opt)}
          </MenuItem>
        ))}
      </Popover>
    </>
  );
}
