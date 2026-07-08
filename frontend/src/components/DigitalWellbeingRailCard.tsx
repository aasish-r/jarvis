import { useMemo } from "react";
import type { PlannerDigitalWellbeing } from "../types/api";

function minutesLabel(minutes: number): string {
  return minutes < 60
    ? `${minutes}m`
    : `${Math.floor(minutes / 60)}h ${minutes % 60}m`;
}

export function DigitalWellbeingRailCard({
  digitalWellbeing,
}: {
  digitalWellbeing: PlannerDigitalWellbeing;
}) {
  const focusDistractedMinutes = useMemo(
    () =>
      Math.round(
        digitalWellbeing.focus_block_compliance.reduce(
          (sum, b) => sum + b.distraction_seconds,
          0,
        ) / 60,
      ),
    [digitalWellbeing.focus_block_compliance],
  );

  const hasFocusDistractions =
    digitalWellbeing.focus_block_compliance.length > 0 &&
    focusDistractedMinutes > 0;

  const isEmpty =
    digitalWellbeing.totals.lost_minutes === 0 &&
    digitalWellbeing.totals.opens === 0 &&
    digitalWellbeing.top_distractions.length === 0;

  return (
    <section className="rounded-2xl border border-border-subtle bg-bg-card p-4 mb-3">
      <div className="text-[10px] uppercase tracking-wider text-accent-gold mb-1">
        Jarvis
      </div>
      <h3 className="font-serif text-lg text-text-primary">
        Digital Wellbeing
      </h3>
      {isEmpty ? (
        <p className="mt-2 text-[11px] text-text-muted">
          No distraction data yet.
        </p>
      ) : (
        <>
          {hasFocusDistractions && (
            <div className="mt-3 flex items-baseline justify-between">
              <div>
                <div className="text-[10px] uppercase tracking-wider text-text-muted">
                  In focus slots
                </div>
                <span className="font-serif text-2xl text-error-primary">
                  {minutesLabel(focusDistractedMinutes)}
                </span>
              </div>
            </div>
          )}
          <div
            className={`mt-3 flex items-baseline justify-between ${hasFocusDistractions ? "border-t border-border-subtle pt-3" : ""}`}
          >
            <div>
              <div className="text-[10px] uppercase tracking-wider text-text-muted">
                Total distracted time
              </div>
              <span className="font-serif text-2xl text-text-primary">
                {minutesLabel(digitalWellbeing.totals.lost_minutes)}
              </span>
            </div>
            <span className="text-[11px] text-text-muted">
              {digitalWellbeing.totals.opens} opens
            </span>
          </div>
          {digitalWellbeing.top_distractions.slice(0, 4).map((item) => (
            <div
              key={`${item.domain}-${item.app_package}`}
              className="mt-3 text-[11px] text-text-primary"
            >
              {item.domain ?? item.app_package ?? "Unknown source"}
            </div>
          ))}
        </>
      )}
    </section>
  );
}
