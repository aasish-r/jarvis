import { useState } from "react";
import { useDeficitSeries } from "../hooks/useDeficitSeries";
import { buildDeficitSummary } from "../lib/buildDeficitSummary";
import type { DeficitWindow } from "../types/api";

const WINDOWS: DeficitWindow[] = ["7d", "30d", "90d"];
const W = 520;
const H = 240;
const PT = 16;
const PB = 28;
const PL = 36;
const PR = 8;

const TITLES: Record<DeficitWindow, string> = {
  "7d": "Deficit this week",
  "30d": "Deficit last 30 days",
  "90d": "Deficit last 90 days",
};

const MIN_BELOW = 200;

export function DeficitChart() {
  const [window, setWindow] = useState<DeficitWindow>("7d");
  const { data } = useDeficitSeries(window);
  const points = data?.points ?? [];
  const summary = data?.summary ?? {
    total_kcal: 0,
    fat_kg: null,
    from_diet: 0,
    from_workouts: 0,
  };
  const display = buildDeficitSummary(summary);

  const yMaxAbove = Math.max(
    1,
    ...points.map((p) =>
      p.is_empty_day ? 0 : Math.max(0, p.diet_savings + p.workout_burn),
    ),
  );
  const yMaxBelow = Math.max(
    MIN_BELOW,
    ...points.map((p) =>
      p.is_empty_day ? 0 : Math.max(0, p.diet_surplus - p.workout_burn),
    ),
  );
  const totalScale = yMaxAbove + yMaxBelow;
  const plotH = H - PT - PB;
  const zeroY = PT + plotH * (yMaxAbove / totalScale);
  const yForAbove = (v: number) => zeroY - (v / yMaxAbove) * (plotH * (yMaxAbove / totalScale));
  const yForBelow = (v: number) => zeroY + (v / yMaxBelow) * (plotH * (yMaxBelow / totalScale));

  const plotW = W - PL - PR;
  const xFor = (i: number) =>
    PL + plotW * ((i + 0.5) / Math.max(points.length, 1));
  const barW = points.length > 0 ? (plotW / points.length) * 0.55 : 0;

  return (
    <section className="mb-6">
      <header className="flex justify-between items-baseline mb-2">
        <h2 className="text-xs uppercase tracking-wide text-text-dim">Deficit</h2>
        <div className="flex gap-1 text-xs">
          {WINDOWS.map((w) => (
            <button
              key={w}
              onClick={() => setWindow(w)}
              className={
                window === w
                  ? "text-text-primary"
                  : "text-text-dim hover:text-text-secondary"
              }
            >
              {w}
            </button>
          ))}
        </div>
      </header>

      <h3 className="font-serif text-2xl text-text-primary mb-1">
        {TITLES[window]}
      </h3>

      {display.empty ? (
        <p className="font-serif italic text-sm text-text-muted py-6">
          Your deficit shows up here once you start logging meals or workouts.
        </p>
      ) : (
        <>
          <div className="flex items-baseline gap-3 mb-2">
            <span className="font-serif text-4xl font-semibold text-text-primary">
              {display.hero}
            </span>
            <span className="font-serif italic text-sm text-text-muted">
              {display.subtitle}
            </span>
          </div>
          <div className="flex gap-5 text-xs text-text-muted mb-3">
            <span className="flex items-center gap-2">
              <span className="inline-block w-2.5 h-2.5 bg-text-secondary rounded-sm" />
              {display.fromDiet}
            </span>
            <span className="flex items-center gap-2">
              <span className="inline-block w-2.5 h-2.5 bg-accent-gold rounded-sm" />
              {display.fromWorkouts}
            </span>
          </div>

          <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-56">
            <g data-testid="deficit-savings-bars">
              {points.map((p, i) => {
                if (p.is_empty_day || p.diet_savings <= 0) return null;
                const h = zeroY - yForAbove(p.diet_savings);
                return (
                  <rect
                    key={p.date}
                    x={xFor(i) - barW / 2}
                    y={zeroY - h}
                    width={barW}
                    height={Math.max(1, h)}
                    rx={2}
                    className="fill-text-secondary"
                  />
                );
              })}
            </g>
            <g data-testid="deficit-workout-bars">
              {points.map((p, i) => {
                if (p.is_empty_day) return null;
                const effective = Math.max(0, p.workout_burn - p.diet_surplus);
                if (effective <= 0) return null;
                const baseTop = zeroY - (zeroY - yForAbove(p.diet_savings));
                const h = (effective / yMaxAbove) * (plotH * (yMaxAbove / totalScale));
                return (
                  <rect
                    key={p.date}
                    x={xFor(i) - barW / 2}
                    y={baseTop - h}
                    width={barW}
                    height={Math.max(1, h)}
                    rx={2}
                    className="fill-accent-gold"
                  />
                );
              })}
            </g>

            <g data-testid="deficit-surplus-bars">
              {points.map((p, i) => {
                if (p.is_empty_day) return null;
                const surplusOver = Math.max(0, p.diet_surplus - p.workout_burn);
                if (surplusOver <= 0) return null;
                const h = yForBelow(surplusOver) - zeroY;
                return (
                  <rect
                    key={p.date}
                    data-surplus="true"
                    x={xFor(i) - barW / 2}
                    y={zeroY}
                    width={barW}
                    height={Math.max(1, h)}
                    rx={2}
                    className="fill-accent-red opacity-85"
                  />
                );
              })}
            </g>

            <g>
              {points.map((p, i) => {
                if (!p.is_empty_day) return null;
                return (
                  <rect
                    key={p.date}
                    x={xFor(i) - barW / 2}
                    y={zeroY - 8}
                    width={barW}
                    height={16}
                    rx={2}
                    className="fill-bg-chip stroke-border-default"
                    strokeDasharray="2 2"
                  />
                );
              })}
            </g>

            <line
              data-testid="deficit-zero-line"
              x1={PL}
              x2={W - PR}
              y1={zeroY}
              y2={zeroY}
              stroke="currentColor"
              strokeWidth={1}
              className="text-text-secondary"
            />
          </svg>
        </>
      )}
    </section>
  );
}
