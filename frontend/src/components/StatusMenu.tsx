import { useEffect, useRef, useState } from "react";

export interface StatusMenuItem {
  label: string;
  onSelect: () => void;
}

interface Props {
  items: StatusMenuItem[];
}

export function StatusMenu({ items }: Props) {
  const [open, setOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    function handleMouseDown(e: MouseEvent) {
      if (
        containerRef.current &&
        !containerRef.current.contains(e.target as Node)
      ) {
        setOpen(false);
      }
    }
    function handleKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") {
        e.stopPropagation();
        setOpen(false);
      }
    }
    document.addEventListener("mousedown", handleMouseDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handleMouseDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [open]);

  if (items.length === 0) return null;

  return (
    <div ref={containerRef} className="relative inline-block">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="border border-border-default text-text-muted px-3 py-1.5 rounded text-xs"
        aria-haspopup="menu"
        aria-expanded={open}
      >
        Change status ▾
      </button>
      {open && (
        <div
          role="menu"
          className="absolute top-full left-0 mt-1 bg-bg-card border border-border-default rounded-md shadow-floating py-1 min-w-[180px] z-50"
        >
          {items.map((item) => (
            <button
              key={item.label}
              type="button"
              role="menuitem"
              onClick={() => {
                setOpen(false);
                item.onSelect();
              }}
              className="block w-full text-left px-3 py-1.5 text-xs text-text-secondary hover:bg-bg-chip"
            >
              {item.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
