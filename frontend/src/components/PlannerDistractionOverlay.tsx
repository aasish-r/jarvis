import { MIN_TIME_BLOCK_HEIGHT_PX, timeToPixel } from "../lib/timeGrid";
import type { PlannerDigitalWellbeingSegment } from "../types/planner";

const SHORT_SESSION_MINUTES = 5;
const DOT_THRESHOLD_PX = 4;
const SHORT_TICK_HEIGHT_PX = 8;
const SHORT_DOT_SIZE_PX = 6;

function isoToLocalClock(iso: string): string {
  const d = new Date(iso);
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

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
      {segments.map((segment, index) => {
        const top = timeToPixel(isoToLocalClock(segment.start));
        const rawHeight = Math.max(
          timeToPixel(isoToLocalClock(segment.end)) - top,
          0,
        );

        if (segment.active_minutes < SHORT_SESSION_MINUTES) {
          if (rawHeight < DOT_THRESHOLD_PX) {
            const dotTop = top + rawHeight / 2 - SHORT_DOT_SIZE_PX / 2;
            return (
              <div
                key={`${segment.start}-${segment.end}-${index}`}
                data-testid="planner-distraction-dot"
                className="absolute left-[57px] rounded-full bg-accent-gold/55"
                style={{
                  top: dotTop,
                  width: SHORT_DOT_SIZE_PX,
                  height: SHORT_DOT_SIZE_PX,
                }}
              />
            );
          }

          return (
            <div
              key={`${segment.start}-${segment.end}-${index}`}
              data-testid="planner-distraction-tick"
              className="absolute left-[58px] w-1 rounded-full bg-accent-gold/60"
              style={{
                top,
                height: Math.max(rawHeight, SHORT_TICK_HEIGHT_PX),
              }}
            />
          );
        }

        return (
          <div
            key={`${segment.start}-${segment.end}-${index}`}
            data-testid="planner-distraction-block"
            className="absolute left-[54px] right-3 rounded-md border border-accent-gold/20 bg-accent-gold/12"
            style={{
              top,
              height: Math.max(rawHeight, MIN_TIME_BLOCK_HEIGHT_PX),
            }}
          />
        );
      })}
    </div>
  );
}
