import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Popover } from "../ui";

interface DropdownItem {
  label: string;
  path: string;
}

interface Props {
  label: string;
  defaultPath: string;
  items: DropdownItem[];
  isActive: boolean;
}

export function VerbDropdown({ label, defaultPath, items, isActive }: Props) {
  const [open, setOpen] = useState(false);
  const timeout = useRef<ReturnType<typeof setTimeout>>(null);
  const anchorRef = useRef<HTMLAnchorElement>(null);

  function handleEnter() {
    if (timeout.current) clearTimeout(timeout.current);
    setOpen(true);
  }

  function handleLeave() {
    timeout.current = setTimeout(() => setOpen(false), 150);
  }

  return (
    <div onMouseEnter={handleEnter} onMouseLeave={handleLeave}>
      <Link
        ref={anchorRef}
        to={defaultPath}
        className={`text-xs tracking-wide transition-colors ${
          isActive
            ? "text-text-primary border-b border-text-primary pb-0.5"
            : "text-text-muted hover:text-text-primary"
        }`}
      >
        {label} {items.length > 0 && "▾"}
      </Link>
      <Popover
        open={open && items.length > 0}
        onClose={() => setOpen(false)}
        anchorRef={anchorRef}
        width={160}
        onMouseEnter={handleEnter}
        onMouseLeave={handleLeave}
      >
        {items.map((item) => (
          <Link
            key={item.path}
            to={item.path}
            onClick={() => setOpen(false)}
            className="block px-3 py-1.5 text-xs text-text-secondary hover:bg-bg-chip"
          >
            {item.label}
          </Link>
        ))}
      </Popover>
    </div>
  );
}
