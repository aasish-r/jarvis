import { useRef, useState } from "react";
import { MenuItem, Popover } from "../ui";

export interface StatusMenuItem {
  label: string;
  onSelect: () => void;
}

interface Props {
  items: StatusMenuItem[];
}

export function StatusMenu({ items }: Props) {
  const [open, setOpen] = useState(false);
  const anchorRef = useRef<HTMLButtonElement>(null);

  if (items.length === 0) return null;

  return (
    <div className="inline-block">
      <button
        ref={anchorRef}
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="min-h-11 rounded border border-border-default px-4 py-1.5 text-xs text-text-muted"
        aria-haspopup="menu"
        aria-expanded={open}
      >
        Change status ▾
      </button>
      <Popover
        open={open}
        onClose={() => setOpen(false)}
        anchorRef={anchorRef}
        width={180}
      >
        {items.map((item) => (
          <MenuItem
            key={item.label}
            onClick={() => {
              setOpen(false);
              item.onSelect();
            }}
          >
            {item.label}
          </MenuItem>
        ))}
      </Popover>
    </div>
  );
}
