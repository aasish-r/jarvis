import { MIN_TIME_BLOCK_HEIGHT_PX, timeToPixel } from "../lib/timeGrid";
import type { PlannerDigitalWellbeingSegment } from "../types/api";

export function PlannerDistractionOverlay({
  segments,
}: {
  segments: PlannerDigitalWellbeingSegment[];
}) {
  if (segments.length === 0) return null;

  return (
    <div
      data-testid="planner-distraction-overlay"
      className="pointer-events-none absolute inset-0 z-0"
    >
      {segments.map((segment) => {
        const top = timeToPixel(segment.start);
        const height = Math.max(
          timeToPixel(segment.end) - top,
          MIN_TIME_BLOCK_HEIGHT_PX / 2,
        );
        return (
          <div
            key={`${segment.start}-${segment.label}`}
            data-testid="planner-distraction-band"
            className="absolute left-[52px] right-2 rounded-md border border-accent-gold/20 bg-accent-gold/10 px-2 py-1 text-[10px] text-text-muted"
            style={{ top, height }}
          >
            {segment.label} · {segment.opens} opens · {segment.active_minutes}m
          </div>
        );
      })}
    </div>
  );
}
