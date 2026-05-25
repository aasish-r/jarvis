import { useCallback, useRef } from "react";

interface Props {
  blockId: string;
  currentEndsAt: string;
  startsAt: string;
  onResize: (id: string, newEndsAt: string) => void;
  rowHeight?: number;
}

const ROW_HEIGHT = 48;
const MIN_DURATION_ROWS = 1; // 30 minutes minimum

/**
 * Bottom-edge resize handle for time blocks.
 * Uses pointer events for vertical drag with 30-min snap.
 */
export function ResizeHandle({
  blockId,
  currentEndsAt,
  startsAt,
  onResize,
  rowHeight = ROW_HEIGHT,
}: Props) {
  const startYRef = useRef(0);
  const initialHeightRef = useRef(0);

  const prefersReducedMotion =
    typeof window !== "undefined" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const handlePointerDown = useCallback(
    (e: React.PointerEvent) => {
      e.preventDefault();
      e.stopPropagation();

      const target = e.currentTarget as HTMLElement;
      target.setPointerCapture(e.pointerId);

      startYRef.current = e.clientY;

      // Calculate initial block height in rows
      const startDate = new Date(startsAt);
      const endDate = new Date(currentEndsAt);
      const durationMs = endDate.getTime() - startDate.getTime();
      const durationRows = Math.round(durationMs / (30 * 60 * 1000));
      initialHeightRef.current = durationRows;

      // Apply styles during drag
      document.body.style.cursor = "ns-resize";
      document.body.style.userSelect = "none";

      const handlePointerMove = (moveEvent: PointerEvent) => {
        // Visual feedback is handled by the parent via CSS variable if needed
        // We just track the delta for the final snap calculation
        void moveEvent;
      };

      const handlePointerUp = (upEvent: PointerEvent) => {
        document.body.style.cursor = "";
        document.body.style.userSelect = "";
        target.releasePointerCapture(upEvent.pointerId);

        document.removeEventListener("pointermove", handlePointerMove);
        document.removeEventListener("pointerup", handlePointerUp);

        const deltaY = upEvent.clientY - startYRef.current;
        const deltaRows = Math.round(deltaY / rowHeight);
        const newDurationRows = Math.max(
          MIN_DURATION_ROWS,
          initialHeightRef.current + deltaRows,
        );

        // Only call onResize if duration actually changed
        if (newDurationRows === initialHeightRef.current) return;

        // Compute new ends_at
        const startDate = new Date(startsAt);
        const newEndsAt = new Date(
          startDate.getTime() + newDurationRows * 30 * 60 * 1000,
        );
        const newEndsAtIso = newEndsAt.toISOString().slice(0, 19);

        onResize(blockId, newEndsAtIso);
      };

      document.addEventListener("pointermove", handlePointerMove);
      document.addEventListener("pointerup", handlePointerUp);
    },
    [blockId, currentEndsAt, startsAt, onResize, rowHeight],
  );

  return (
    <div
      className="absolute bottom-0 left-1/2 -translate-x-1/2 z-10 group-hover:bg-accent-gold bg-border-default"
      style={{
        width: 20,
        height: 2,
        cursor: "ns-resize",
        touchAction: "none",
        transition: prefersReducedMotion ? "none" : "background-color 0.15s",
      }}
      onPointerDown={handlePointerDown}
      role="separator"
      aria-label="Resize block duration"
      aria-orientation="horizontal"
    />
  );
}
