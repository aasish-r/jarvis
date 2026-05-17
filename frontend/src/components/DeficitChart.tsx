import { useEffect, useRef, useState } from "react";
import { useDeficitSeries } from "../hooks/useDeficitSeries";
import { buildDeficitSummary } from "../lib/buildDeficitSummary";
import type { DeficitPoint, DeficitWindow } from "../types/api";

const WINDOWS: DeficitWindow[] = ["7d", "30d", "90d"];
const W = 520;
const H = 260;
const PT = 16;
const PB = 36;
const PL = 44;
const PR = 8;

const TITLES: Record<DeficitWindow, string> = {
  "7d": "Deficit this week",
  "30d": "Deficit last 30 days",
  "90d": "Deficit last 90 days",
};

const MIN_BELOW = 200;
const DOW = ["S", "M", "T", "W", "T", "F", "S"];

function parseLocalISODate(iso: string): Date {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, (m ?? 1) - 1, d ?? 1);
}

function niceStep(raw: number): number {
  if (raw <= 0) return 1;
  const exp = Math.pow(10, Math.floor(Math.log10(raw)));
  const m = raw / exp;
  let nice: number;
  if (m < 1.5) nice = 1;
  else if (m < 3.5) nice = 2;
  else if (m < 7.5) nice = 5;
  else nice = 10;
  return nice * exp;
}

function tickValues(yMax: number, count: number): number[] {
  const step = niceStep(yMax / Math.max(count, 1));
  const ticks: number[] = [];
  for (let v = 0; v <= yMax + step / 2; v += step) ticks.push(v);
  return ticks;
}

function xLabelFor(date: string, window: DeficitWindow): string {
  const d = parseLocalISODate(date);
  if (window === "7d") return DOW[d.getDay()];
  return String(d.getDate());
}

function tooltipBody(p: DeficitPoint): {
  total: number;
  signed: string;
  diet: number;
  workouts: number;
} {
  const dietNet = p.diet_savings - p.diet_surplus;
  const total = dietNet + p.workout_burn;
  const signed =
    total === 0
      ? "Even"
      : total > 0
        ? `${Math.round(total).toLocaleString()} kcal saved`
        : `${Math.round(-total).toLocaleString()} kcal over`;
  return { total, signed, diet: dietNet, workouts: p.workout_burn };
}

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

  const rawYMaxAbove = Math.max(
    1,
    ...points.map((p) =>
      p.is_empty_day ? 0 : Math.max(0, p.diet_savings + p.workout_burn),
    ),
  );
  const rawYMaxBelow = Math.max(
    MIN_BELOW,
    ...points.map((p) =>
      p.is_empty_day ? 0 : Math.max(0, p.diet_surplus - p.workout_burn),
    ),
  );
  const ticksAbove = tickValues(rawYMaxAbove, 3);
  const ticksBelow = tickValues(rawYMaxBelow, 2);
  const yMaxAbove = ticksAbove[ticksAbove.length - 1] ?? rawYMaxAbove;
  const yMaxBelow = ticksBelow[ticksBelow.length - 1] ?? rawYMaxBelow;

  const totalScale = yMaxAbove + yMaxBelow;
  const plotH = H - PT - PB;
  const zeroY = PT + plotH * (yMaxAbove / totalScale);
  const yForAbove = (v: number) =>
    zeroY - (v / yMaxAbove) * (plotH * (yMaxAbove / totalScale));
  const yForBelow = (v: number) =>
    zeroY + (v / yMaxBelow) * (plotH * (yMaxBelow / totalScale));

  const plotW = W - PL - PR;
  const xFor = (i: number) =>
    PL + plotW * ((i + 0.5) / Math.max(points.length, 1));
  const barW = points.length > 0 ? (plotW / points.length) * 0.55 : 0;

  const [activeIdx, setActiveIdx] = useState<number | null>(null);
  const wrapRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (activeIdx === null) return;
    function onPointerDown(e: PointerEvent) {
      if (!wrapRef.current) return;
      if (!wrapRef.current.contains(e.target as Node)) setActiveIdx(null);
    }
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") setActiveIdx(null);
    }
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [activeIdx]);

  const xLabelStep =
    window === "7d" ? 1 : window === "30d" ? 5 : window === "90d" ? 10 : 1;

  const active: DeficitPoint | null =
    activeIdx !== null && activeIdx < points.length ? points[activeIdx] : null;

  return (
    <section className="mb-6">
      <header className="flex justify-between items-baseline mb-2">
        <h2 className="text-xs uppercase tracking-wide text-text-dim">
          Deficit
        </h2>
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

          <div ref={wrapRef} className="relative">
            <svg
              viewBox={`0 0 ${W} ${H}`}
              className="w-full h-64"
              preserveAspectRatio="none"
              role="img"
              aria-label={TITLES[window]}
            >
              {/* Gridlines + y-axis labels (above zero) */}
              <g data-testid="deficit-y-axis">
                {ticksAbove.map((t) => (
                  <g key={`a-${t}`}>
                    <line
                      x1={PL}
                      x2={W - PR}
                      y1={yForAbove(t)}
                      y2={yForAbove(t)}
                      stroke="currentColor"
                      strokeWidth={1}
                      className="text-border-subtle"
                    />
                    <text
                      x={PL - 6}
                      y={yForAbove(t) + 3}
                      textAnchor="end"
                      className="fill-text-dim text-[10px]"
                    >
                      {t === 0 ? "0" : `+${Math.round(t).toLocaleString()}`}
                    </text>
                  </g>
                ))}
                {ticksBelow.slice(1).map((t) => (
                  <g key={`b-${t}`}>
                    <line
                      x1={PL}
                      x2={W - PR}
                      y1={yForBelow(t)}
                      y2={yForBelow(t)}
                      stroke="currentColor"
                      strokeWidth={1}
                      className="text-border-subtle"
                    />
                    <text
                      x={PL - 6}
                      y={yForBelow(t) + 3}
                      textAnchor="end"
                      className="fill-text-dim text-[10px]"
                    >
                      −{Math.round(t).toLocaleString()}
                    </text>
                  </g>
                ))}
              </g>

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
                      className={
                        activeIdx === i
                          ? "fill-text-primary"
                          : "fill-text-secondary"
                      }
                    />
                  );
                })}
              </g>
              <g data-testid="deficit-workout-bars">
                {points.map((p, i) => {
                  if (p.is_empty_day) return null;
                  const effective = Math.max(
                    0,
                    p.workout_burn - p.diet_surplus,
                  );
                  if (effective <= 0) return null;
                  const baseTop = zeroY - (zeroY - yForAbove(p.diet_savings));
                  const h =
                    (effective / yMaxAbove) *
                    (plotH * (yMaxAbove / totalScale));
                  return (
                    <rect
                      key={p.date}
                      x={xFor(i) - barW / 2}
                      y={baseTop - h}
                      width={barW}
                      height={Math.max(1, h)}
                      rx={2}
                      className={
                        activeIdx === i
                          ? "fill-accent-gold-soft"
                          : "fill-accent-gold"
                      }
                    />
                  );
                })}
              </g>

              <g data-testid="deficit-surplus-bars">
                {points.map((p, i) => {
                  if (p.is_empty_day) return null;
                  const surplusOver = Math.max(
                    0,
                    p.diet_surplus - p.workout_burn,
                  );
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
                      className={
                        activeIdx === i
                          ? "fill-accent-red"
                          : "fill-accent-red opacity-85"
                      }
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

              {/* Hit-targets for tooltip */}
              <g>
                {points.map((p, i) => (
                  <rect
                    key={`hit-${p.date}`}
                    x={xFor(i) - plotW / Math.max(points.length, 1) / 2}
                    y={PT}
                    width={plotW / Math.max(points.length, 1)}
                    height={plotH}
                    fill="transparent"
                    style={{ cursor: "pointer" }}
                    onMouseEnter={() => setActiveIdx(i)}
                    onMouseLeave={() => setActiveIdx(null)}
                    onClick={() =>
                      setActiveIdx((cur) => (cur === i ? null : i))
                    }
                  />
                ))}
              </g>

              {/* X-axis labels */}
              <g data-testid="deficit-x-axis">
                {points.map((p, i) => {
                  if (i % xLabelStep !== 0 && i !== points.length - 1)
                    return null;
                  return (
                    <text
                      key={p.date}
                      x={xFor(i)}
                      y={H - PB + 14}
                      textAnchor="middle"
                      className="fill-text-dim text-[10px]"
                    >
                      {xLabelFor(p.date, window)}
                    </text>
                  );
                })}
              </g>
            </svg>

            {active && activeIdx !== null && (
              <div
                data-testid="deficit-tooltip"
                role="tooltip"
                className="pointer-events-none absolute z-10 -translate-x-1/2 -translate-y-full rounded-md border border-border-default bg-bg-card px-3 py-2 text-xs shadow-floating"
                style={{
                  left: `${(xFor(activeIdx) / W) * 100}%`,
                  top: `${(zeroY / H) * 100}%`,
                  marginTop: -8,
                }}
              >
                <div className="font-medium text-text-primary">
                  {parseLocalISODate(active.date).toLocaleDateString(
                    undefined,
                    {
                      weekday: "short",
                      month: "short",
                      day: "numeric",
                    },
                  )}
                </div>
                {active.is_empty_day ? (
                  <div className="text-text-dim">
                    Incomplete tracking — log or skip breakfast, lunch, and
                    dinner so this day counts toward your deficit.
                  </div>
                ) : (
                  <>
                    <div className="text-text-secondary">
                      {tooltipBody(active).signed}
                    </div>
                    <div className="text-text-dim">
                      Diet: {tooltipBody(active).diet >= 0 ? "+" : "−"}
                      {Math.abs(
                        Math.round(tooltipBody(active).diet),
                      ).toLocaleString()}
                      {" · "}
                      Workouts: +
                      {Math.round(
                        tooltipBody(active).workouts,
                      ).toLocaleString()}
                    </div>
                  </>
                )}
              </div>
            )}
          </div>
        </>
      )}
    </section>
  );
}
