import { useEffect, useRef, useState } from "react";
import { useSuggestions } from "../hooks/useSuggestions";
import { BellCard } from "./BellCard";

export function BellDropdown() {
  const { suggestions, count, approve, dismiss, edit } = useSuggestions();
  const [open, setOpen] = useState(false);
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function handleClick(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) {
        setOpen(false);
        setExpandedId(null);
      }
    }
    if (open) document.addEventListener("mousedown", handleClick);
    return () => document.removeEventListener("mousedown", handleClick);
  }, [open]);

  useEffect(() => {
    function handleKey(e: KeyboardEvent) {
      if (e.key === "Escape") {
        setOpen(false);
        setExpandedId(null);
      }
    }
    if (open) document.addEventListener("keydown", handleKey);
    return () => document.removeEventListener("keydown", handleKey);
  }, [open]);

  useEffect(() => {
    if (!open || !ref.current) return;
    const focusable = ref.current.querySelectorAll<HTMLElement>(
      'button, [href], input, [tabindex]:not([tabindex="-1"])',
    );
    if (focusable.length > 0) focusable[0].focus();
  }, [open, suggestions]);

  return (
    <div className="relative" ref={ref}>
      <button
        onClick={() => {
          const next = !open;
          setOpen(next);
          if (!next) setExpandedId(null);
        }}
        className="relative text-text-muted hover:text-text-primary"
        aria-label={`Notifications${count > 0 ? `, ${count} pending` : ""}`}
      >
        <svg
          className="w-5 h-5"
          fill="none"
          viewBox="0 0 24 24"
          stroke="currentColor"
          strokeWidth={1.5}
        >
          <path
            strokeLinecap="round"
            strokeLinejoin="round"
            d="M14.857 17.082a23.848 23.848 0 0 0 5.454-1.31A8.967 8.967 0 0 1 18 9.75V9A6 6 0 0 0 6 9v.75a8.967 8.967 0 0 1-2.312 6.022c1.733.64 3.56 1.085 5.455 1.31m5.714 0a24.255 24.255 0 0 1-5.714 0m5.714 0a3 3 0 1 1-5.714 0"
          />
        </svg>
        {count > 0 && (
          <span className="absolute -top-1 -right-1 w-3.5 h-3.5 bg-accent-red text-white text-[9px] font-medium rounded-full flex items-center justify-center">
            {count > 9 ? "9+" : count}
          </span>
        )}
      </button>

      {open && (
        <div className="absolute right-0 top-full mt-2 w-[380px] max-h-[560px] overflow-y-auto bg-bg-card border border-border-default rounded-lg shadow-floating z-50">
          <div className="px-4 py-3 border-b border-border-subtle flex items-center justify-between">
            <span className="text-sm font-medium text-text-primary">
              Pending suggestions
            </span>
            <span className="text-sm text-text-dim">{count}</span>
          </div>

          {suggestions.length === 0 ? (
            <p className="px-4 py-8 text-sm italic text-text-dim text-center">
              No pending suggestions
            </p>
          ) : (
            suggestions.map((s) => (
              <BellCard
                key={s.id}
                suggestion={s}
                expanded={expandedId === s.id}
                onToggleExpand={() =>
                  setExpandedId((prev) => (prev === s.id ? null : s.id))
                }
                onApprove={() => approve(s.id)}
                onDismiss={() => dismiss(s.id)}
                onEdit={(text) => edit(s.id, text)}
              />
            ))
          )}
        </div>
      )}
    </div>
  );
}
