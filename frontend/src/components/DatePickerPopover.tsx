import { useEffect, useRef, useState } from "react";
import DatePicker from "react-datepicker";
import "react-datepicker/dist/react-datepicker.css";

interface Props {
  x: number;
  y: number;
  onConfirm: (isoDate: string) => void;
  onCancel: () => void;
}

function toIso(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

export function DatePickerPopover({ x, y, onConfirm, onCancel }: Props) {
  const [date, setDate] = useState<Date | null>(new Date());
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
      className="fixed z-50 bg-bg-card border border-border-default rounded-md shadow-floating p-3"
    >
      <DatePicker
        selected={date}
        onChange={(d: Date | null) => setDate(d)}
        inline
      />
      <div className="flex justify-end gap-2 mt-2">
        <button
          type="button"
          onClick={onCancel}
          className="border border-border-default text-text-muted px-3 py-1 rounded text-xs"
        >
          Cancel
        </button>
        <button
          type="button"
          disabled={!date}
          onClick={() => date && onConfirm(toIso(date))}
          className="bg-text-primary text-bg-page px-3 py-1 rounded text-xs disabled:opacity-50"
        >
          Schedule
        </button>
      </div>
    </div>
  );
}
