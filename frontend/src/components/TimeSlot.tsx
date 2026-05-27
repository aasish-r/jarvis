import { useDroppable } from "@dnd-kit/core";
import type { ReactNode } from "react";

interface Props {
  time: string; // HH:MM format like "09:00"
  isHour: boolean;
  onCreateClick?: (time: string) => void;
  children?: ReactNode;
}

function addThirtyMinutes(time: string): string {
  const [h, m] = time.split(":").map(Number);
  const totalMin = h * 60 + m + 30;
  const newH = Math.floor(totalMin / 60) % 24;
  const newM = totalMin % 60;
  return `${String(newH).padStart(2, "0")}:${String(newM).padStart(2, "0")}`;
}

export function TimeSlot({ time, isHour, onCreateClick, children }: Props) {
  const { setNodeRef, isOver } = useDroppable({
    id: `slot-${time}`,
    data: { zone: "grid-slot", startsAt: time },
  });

  const endTime = addThirtyMinutes(time);

  return (
    <div
      ref={setNodeRef}
      className="relative"
      style={{ height: 48 }}
      aria-label={`${time} to ${endTime}`}
      onClick={() => onCreateClick?.(time)}
    >
      {/* Slot border line */}
      <div
        className="absolute inset-x-0 bottom-0"
        style={{
          borderBottom: isHour
            ? "1px solid var(--color-border-default)"
            : "1px dashed var(--color-border-subtle)",
        }}
      />

      {/* Drop highlight */}
      {isOver && (
        <div
          className="absolute inset-0 flex items-center justify-center z-10 rounded"
          style={{
            background: "rgba(200, 155, 99, 0.1)",
            border: "2px dashed var(--color-accent-gold-pale)",
          }}
        >
          <span className="text-[11px] text-accent-gold font-medium">
            Drop here - {time}-{endTime}
          </span>
        </div>
      )}

      {children}
    </div>
  );
}
