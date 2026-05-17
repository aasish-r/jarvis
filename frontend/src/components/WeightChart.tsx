import { useEffect, useRef, useState } from "react";
import { useWeightSeries } from "../hooks/useWeightSeries";
import type { WeightWindow } from "../types/api";

const WINDOWS: WeightWindow[] = ["30d", "90d", "1y"];
const WIDTH = 480;
const HEIGHT = 200;
const PT = 16;
const PB = 32;
const PL = 40;
const PR = 8;

const MONTHS = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
];

function parseLocalISODate(iso: string): Date {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, (m ?? 1) - 1, d ?? 1);
}

function niceStep(raw: number): number {
  if (raw <= 0) return 0.5;
  const exp = Math.pow(10, Math.floor(Math.log10(raw)));
  const m = raw / exp;
  let nice: number;
  if (m < 1.5) nice = 1;
  else if (m < 3.5) nice = 2;
  else if (m < 7.5) nice = 5;
  else nice = 10;
  return nice * exp;
}

function tickValuesAround(
  min: number,
  max: number,
  count: number,
): { ticks: number[]; lo: number; hi: number } {
  const range = max - min || 1;
  const step = niceStep(range / Math.max(count, 1));
  const lo = Math.floor(min / step) * step;
  const hi = Math.ceil(max / step) * step;
  const ticks: number[] = [];
  for (let v = lo; v <= hi + step / 2; v += step)
    ticks.push(Number(v.toFixed(2)));
  return { ticks, lo, hi };
}

function xLabelFor(date: string, window: WeightWindow): string {
  const d = parseLocalISODate(date);
  if (window === "1y") return MONTHS[d.getMonth()];
  return `${d.getMonth() + 1}/${d.getDate()}`;
}

export function WeightChart() {
  const [window, setWindow] = useState<WeightWindow>("30d");
  const { data, isLoading } = useWeightSeries(window);
  const points = data?.points ?? [];

  const empty = !isLoading && points.length === 0;
  const hasPoints = points.length > 0;

  const xs = points.map((_, i) =>
    points.length === 1
      ? WIDTH / 2
      : PL + (i * (WIDTH - PL - PR)) / (points.length - 1),
  );
  const weights = points.map((p) => p.weight_kg);
  const rawMin = hasPoints ? Math.min(...weights) : 0;
  const rawMax = hasPoints ? Math.max(...weights) : 0;
  const padded = (rawMax - rawMin) * 0.15 || 0.5;
  const { ticks, lo, hi } = tickValuesAround(
    rawMin - padded,
    rawMax + padded,
    4,
  );
  const yRange = hi - lo || 1;
  const yFor = (w: number) => PT + (HEIGHT - PT - PB) * (1 - (w - lo) / yRange);

  const linePath = points
    .map((p, i) => `${i === 0 ? "M" : "L"} ${xs[i]} ${yFor(p.weight_kg)}`)
    .join(" ");
  const maPoints = points.filter((p) => p.ma7 !== null);
  const maPath = maPoints
    .map(
      (p, i) =>
        `${i === 0 ? "M" : "L"} ${xs[points.indexOf(p)]} ${yFor(p.ma7 as number)}`,
    )
    .join(" ");

  // Sparser x-labels for longer windows.
  const xLabelStep = (() => {
    const n = points.length;
    if (n <= 1) return 1;
    if (window === "30d") return Math.max(1, Math.ceil(n / 5));
    if (window === "90d") return Math.max(1, Math.ceil(n / 6));
    return Math.max(1, Math.ceil(n / 6));
  })();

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

  const active =
    activeIdx !== null && activeIdx < points.length ? points[activeIdx] : null;

  return (
    <section className="mb-6">
      <header className="flex justify-between items-baseline mb-2">
        <h2 className="text-xs uppercase tracking-wide text-text-dim">
          Weight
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

      {empty ? (
        <p className="italic text-sm text-text-dim py-6">
          Weight shows up here.
        </p>
      ) : hasPoints ? (
        <div ref={wrapRef} className="relative">
          <svg
            viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
            className="w-full h-48"
            preserveAspectRatio="none"
            role="img"
            aria-label="Weight over time"
          >
            {/* Gridlines + y-axis labels */}
            <g data-testid="weight-y-axis">
              {ticks.map((t) => (
                <g key={t}>
                  <line
                    x1={PL}
                    x2={WIDTH - PR}
                    y1={yFor(t)}
                    y2={yFor(t)}
                    stroke="currentColor"
                    strokeWidth={1}
                    className="text-border-subtle"
                  />
                  <text
                    x={PL - 6}
                    y={yFor(t) + 3}
                    textAnchor="end"
                    className="fill-text-dim text-[10px]"
                  >
                    {t.toFixed(1)}
                  </text>
                </g>
              ))}
            </g>

            <path
              data-testid="weight-line"
              d={linePath}
              fill="none"
              stroke="currentColor"
              strokeWidth={1.25}
              className="text-text-secondary"
            />
            {points.map((p, i) => (
              <circle
                key={p.date}
                cx={xs[i]}
                cy={yFor(p.weight_kg)}
                r={activeIdx === i ? 4 : 2.5}
                className={
                  activeIdx === i ? "fill-text-primary" : "fill-text-secondary"
                }
              />
            ))}
            {maPath && (
              <path
                data-testid="weight-ma7"
                d={maPath}
                fill="none"
                stroke="currentColor"
                strokeWidth={1.5}
                className="text-accent-gold"
              />
            )}

            {/* Hit-targets for tooltip */}
            <g>
              {points.map((p, i) => {
                const slot =
                  points.length > 1
                    ? (WIDTH - PL - PR) / (points.length - 1)
                    : WIDTH;
                return (
                  <rect
                    key={`hit-${p.date}`}
                    x={xs[i] - slot / 2}
                    y={PT}
                    width={slot}
                    height={HEIGHT - PT - PB}
                    fill="transparent"
                    style={{ cursor: "pointer" }}
                    onMouseEnter={() => setActiveIdx(i)}
                    onMouseLeave={() => setActiveIdx(null)}
                    onClick={() =>
                      setActiveIdx((cur) => (cur === i ? null : i))
                    }
                  />
                );
              })}
            </g>

            {/* X-axis labels */}
            <g data-testid="weight-x-axis">
              {points.map((p, i) => {
                if (i % xLabelStep !== 0 && i !== points.length - 1)
                  return null;
                return (
                  <text
                    key={p.date}
                    x={xs[i]}
                    y={HEIGHT - PB + 14}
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
              data-testid="weight-tooltip"
              role="tooltip"
              className="pointer-events-none absolute z-10 -translate-x-1/2 -translate-y-full rounded-md border border-border-default bg-bg-card px-3 py-2 text-xs shadow-floating"
              style={{
                left: `${(xs[activeIdx] / WIDTH) * 100}%`,
                top: `${(yFor(active.weight_kg) / HEIGHT) * 100}%`,
                marginTop: -10,
              }}
            >
              <div className="font-medium text-text-primary">
                {parseLocalISODate(active.date).toLocaleDateString(undefined, {
                  weekday: "short",
                  month: "short",
                  day: "numeric",
                })}
              </div>
              <div className="text-text-secondary">
                {active.weight_kg.toFixed(1)} kg
              </div>
              {active.ma7 !== null && (
                <div className="text-text-dim">
                  7-day avg: {(active.ma7 as number).toFixed(1)} kg
                </div>
              )}
            </div>
          )}
        </div>
      ) : null}
    </section>
  );
}
