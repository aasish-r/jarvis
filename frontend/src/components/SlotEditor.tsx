import { useCallback, useEffect, useRef } from "react";
import type { PlannerTimeBlock } from "../types/api";

interface SlotEditorProps {
  block: PlannerTimeBlock;
  anchorRect: { top: number; left: number; width: number };
  onUpdateDuration: (id: string, newEndsAt: string) => void;
  onClose: () => void;
}

const DURATION_OPTIONS = [
  { label: "15m", minutes: 15 },
  { label: "30m", minutes: 30 },
  { label: "45m", minutes: 45 },
  { label: "1h", minutes: 60 },
  { label: "1.5h", minutes: 90 },
  { label: "2h", minutes: 120 },
];

function formatTime(isoOrTime: string): string {
  if (isoOrTime.includes("T")) {
    return isoOrTime.split("T")[1].slice(0, 5);
  }
  return isoOrTime.slice(0, 5);
}

function getBlockDurationMinutes(startsAt: string, endsAt: string): number {
  const startParts = formatTime(startsAt).split(":").map(Number);
  const endParts = formatTime(endsAt).split(":").map(Number);
  const startMin = startParts[0] * 60 + startParts[1];
  const endMin = endParts[0] * 60 + endParts[1];
  return endMin - startMin;
}

function computeNewEndsAt(startsAt: string, durationMinutes: number): string {
  // Parse start time
  let datePart = "";
  let timePart: string;
  if (startsAt.includes("T")) {
    [datePart, timePart] = startsAt.split("T");
  } else {
    timePart = startsAt;
  }
  const [hours, minutes] = timePart.split(":").map(Number);
  const totalMinutes = hours * 60 + minutes + durationMinutes;
  const newHours = Math.floor(totalMinutes / 60) % 24;
  const newMinutes = totalMinutes % 60;
  const newTime = `${String(newHours).padStart(2, "0")}:${String(newMinutes).padStart(2, "0")}`;

  if (datePart) {
    // Preserve seconds/timezone if present in original
    return `${datePart}T${newTime}:00`;
  }
  return newTime;
}

export function SlotEditor({
  block,
  anchorRect,
  onUpdateDuration,
  onClose,
}: SlotEditorProps) {
  const ref = useRef<HTMLDivElement>(null);
  const currentDuration = getBlockDurationMinutes(block.starts_at, block.ends_at);
  const title = block.tasks?.[0]?.title || block.notes || "Untitled block";

  // Click-outside handler
  useEffect(() => {
    function handleClickOutside(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) {
        onClose();
      }
    }
    // Delay listener attachment to avoid immediate close from the same click
    const timer = setTimeout(() => {
      document.addEventListener("mousedown", handleClickOutside);
    }, 0);
    return () => {
      clearTimeout(timer);
      document.removeEventListener("mousedown", handleClickOutside);
    };
  }, [onClose]);

  // Close on Escape
  useEffect(() => {
    function handleKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [onClose]);

  const handleDurationSelect = useCallback(
    (minutes: number) => {
      const newEndsAt = computeNewEndsAt(block.starts_at, minutes);
      onUpdateDuration(block.id, newEndsAt);
      onClose();
    },
    [block.id, block.starts_at, onUpdateDuration, onClose],
  );

  return (
    <div
      ref={ref}
      className="fixed bg-bg-card border border-border-default rounded-md shadow-lg p-3 min-w-[200px]"
      style={{
        top: anchorRect.top,
        left: anchorRect.left,
        width: Math.max(anchorRect.width, 200),
        zIndex: 9999,
      }}
      role="dialog"
      aria-label="Edit block duration"
    >
      {/* Block title */}
      <div className="text-[11px] font-medium text-text-primary truncate mb-1">
        {title}
      </div>

      {/* Current time range */}
      <div className="text-[10px] text-text-dim mb-2">
        {formatTime(block.starts_at)} - {formatTime(block.ends_at)}
      </div>

      {/* Duration pills */}
      <div className="flex flex-wrap gap-1.5">
        {DURATION_OPTIONS.map(({ label, minutes }) => {
          const isActive = currentDuration === minutes;
          return (
            <button
              key={label}
              type="button"
              onClick={() => handleDurationSelect(minutes)}
              className={`px-2 py-0.5 text-[10px] rounded-full border transition-colors ${
                isActive
                  ? "bg-accent-gold text-white border-accent-gold"
                  : "bg-bg-chip border-border-default text-text-primary hover:border-accent-gold-pale"
              }`}
              aria-pressed={isActive}
              aria-label={`Set duration to ${label}`}
            >
              {label}
            </button>
          );
        })}
      </div>
    </div>
  );
}
