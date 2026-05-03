import { useEffect, useRef, useState } from "react";

interface Props {
  x: number;
  y: number;
  onConfirm: (reason: string | null) => void;
  onCancel: () => void;
}

export function SkipReasonPopover({ x, y, onConfirm, onCancel }: Props) {
  const [reason, setReason] = useState("");
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function handleMouseDown(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) {
        onCancel();
      }
    }
    function handleKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") onCancel();
    }
    document.addEventListener("mousedown", handleMouseDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handleMouseDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [onCancel]);

  return (
    <div
      ref={ref}
      style={{ left: x, top: y }}
      className="fixed z-50 bg-bg-card border border-border-default rounded-md shadow-floating p-3 w-[260px] space-y-2"
    >
      <label className="block text-[10px] uppercase tracking-wider text-text-dim">
        Skip reason (optional)
      </label>
      <input
        autoFocus
        type="text"
        value={reason}
        onChange={(e) => setReason(e.target.value)}
        placeholder="Why skip?"
        className="w-full border border-border-default rounded px-2 py-1 text-xs"
        onKeyDown={(e) => {
          if (e.key === "Enter") onConfirm(reason.trim() || null);
        }}
      />
      <div className="flex justify-end gap-2">
        <button
          type="button"
          onClick={onCancel}
          className="border border-border-default text-text-muted px-3 py-1 rounded text-xs"
        >
          Cancel
        </button>
        <button
          type="button"
          onClick={() => onConfirm(reason.trim() || null)}
          className="bg-text-primary text-bg-page px-3 py-1 rounded text-xs"
        >
          Skip
        </button>
      </div>
    </div>
  );
}
