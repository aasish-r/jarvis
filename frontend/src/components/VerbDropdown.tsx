import { useRef, useState } from "react";
import { Link } from "react-router-dom";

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

  function handleEnter() {
    if (timeout.current) clearTimeout(timeout.current);
    setOpen(true);
  }

  function handleLeave() {
    timeout.current = setTimeout(() => setOpen(false), 150);
  }

  return (
    <div
      className="relative"
      onMouseEnter={handleEnter}
      onMouseLeave={handleLeave}
    >
      <Link
        to={defaultPath}
        className={`text-xs tracking-wide transition-colors ${
          isActive
            ? "text-text-primary border-b border-text-primary pb-0.5"
            : "text-text-muted hover:text-text-primary"
        }`}
      >
        {label} {items.length > 0 && "▾"}
      </Link>
      {open && items.length > 0 && (
        <div className="absolute top-full left-0 mt-1 bg-bg-card border border-border-default rounded-md shadow-floating py-1 min-w-[140px] z-50">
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
        </div>
      )}
    </div>
  );
}
