import { useEffect, useRef, useState } from "react";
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

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        className={open ? pillActive : pillIdle}
      >
        {value ? format(value) : "—"}
      </button>
      {open && (
        <div className="absolute top-full left-0 mt-1 bg-bg-card border border-border-default rounded-lg shadow-floating z-10 py-1 min-w-[120px]">
          {options.map((opt) => (
            <button
              key={opt}
              type="button"
              onClick={() => {
                onChange(opt);
                setOpen(false);
              }}
              className={`block w-full text-left px-3 py-1.5 text-[11px] hover:bg-bg-chip ${
                opt === value
                  ? "text-text-primary font-medium"
                  : "text-text-muted"
              }`}
            >
              {format(opt)}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
