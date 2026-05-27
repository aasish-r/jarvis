import { useCallback, useRef } from "react";

interface Props {
  blockId: string;
  startsAt: string;
  endsAt: string;
  edge: "top" | "bottom";
  onResize: (
    id: string,
    next: { starts_at?: string; ends_at?: string },
  ) => void;
  rowHeight?: number;
}

const ROW_HEIGHT = 48;
const SNAP_MIN = 15;
const SNAP_MS = SNAP_MIN * 60 * 1000;
const PX_PER_SNAP = ROW_HEIGHT / 2;
const MIN_DURATION_SNAPS = 1;

function toIsoLocal(d: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
}

export function ResizeHandle({
  blockId,
  startsAt,
  endsAt,
  edge,
  onResize,
  rowHeight = ROW_HEIGHT,
}: Props) {
  const startYRef = useRef(0);
  const initialSnapsRef = useRef(0);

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

      const start = new Date(startsAt);
      const end = new Date(endsAt);
      initialSnapsRef.current = Math.round(
        (end.getTime() - start.getTime()) / SNAP_MS,
      );

      document.body.style.cursor = "ns-resize";
      document.body.style.userSelect = "none";

      const pxPerSnap = rowHeight / 2;

      const handlePointerMove = () => {};

      const handlePointerUp = (upEvent: PointerEvent) => {
        document.body.style.cursor = "";
        document.body.style.userSelect = "";
        target.releasePointerCapture(upEvent.pointerId);

        document.removeEventListener("pointermove", handlePointerMove);
        document.removeEventListener("pointerup", handlePointerUp);

        const deltaY = upEvent.clientY - startYRef.current;
        const deltaSnaps = Math.round(deltaY / pxPerSnap);
        if (deltaSnaps === 0) return;

        if (edge === "bottom") {
          const newSnaps = Math.max(
            MIN_DURATION_SNAPS,
            initialSnapsRef.current + deltaSnaps,
          );
          if (newSnaps === initialSnapsRef.current) return;
          const newEnd = new Date(start.getTime() + newSnaps * SNAP_MS);
          onResize(blockId, { ends_at: toIsoLocal(newEnd) });
        } else {
          // top: shrinking duration when dragging down (positive delta)
          const newSnaps = Math.max(
            MIN_DURATION_SNAPS,
            initialSnapsRef.current - deltaSnaps,
          );
          if (newSnaps === initialSnapsRef.current) return;
          const newStart = new Date(end.getTime() - newSnaps * SNAP_MS);
          onResize(blockId, { starts_at: toIsoLocal(newStart) });
        }
      };

      document.addEventListener("pointermove", handlePointerMove);
      document.addEventListener("pointerup", handlePointerUp);
    },
    [blockId, startsAt, endsAt, edge, onResize, rowHeight],
  );

  const positionStyle =
    edge === "bottom" ? { bottom: 0 } : { top: 0 };

  return (
    <div
      className="absolute left-1/2 -translate-x-1/2 z-10 group-hover:bg-accent-gold bg-border-default"
      style={{
        ...positionStyle,
        width: 20,
        height: 2,
        cursor: "ns-resize",
        touchAction: "none",
        transition: prefersReducedMotion ? "none" : "background-color 0.15s",
      }}
      onPointerDown={handlePointerDown}
      role="separator"
      aria-label={
        edge === "top"
          ? "Resize block start time"
          : "Resize block end time"
      }
      aria-orientation="horizontal"
    />
  );
}
