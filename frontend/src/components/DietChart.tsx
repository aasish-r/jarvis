import { useEffect, useRef, useState } from "react";
import { useKcalSeries } from "../hooks/useKcalSeries";
import { buildDietCaption } from "../lib/buildDietCaption";
import type { KcalPoint, KcalWindow } from "../types/api";

const WINDOWS: KcalWindow[] = ["7d", "30d", "90d"];
const W = 520;
const H = 220;
const PT = 24;
const PB = 36;
const PL = 44;
const PR = 8;

const TITLES: Record<KcalWindow, string> = {
  "7d": "Eaten vs target this week",
  "30d": "Eaten vs target last 30 days",
  "90d": "Eaten vs target last 90 days",
};

const DOW = ["S", "M", "T", "W", "T", "F", "S"];

function parseLocalISODate(iso: string): Date {
  // Parse YYYY-MM-DD as a local-tz date so day-of-week aligns with the user's day.
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, (m ?? 1) - 1, d ?? 1);
}

function tickValues(yMax: number): number[] {
  // 4 round ticks from 0 -> just above yMax.
  const step = niceStep(yMax / 4);
  const ticks: number[] = [];
  for (let v = 0; v <= yMax + step / 2; v += step) {
    ticks.push(v);
  }
  return ticks;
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

function xLabelFor(date: string, window: KcalWindow): string {
  const d = parseLocalISODate(date);
  if (window === "7d") return DOW[d.getDay()];
  // Show day-of-month roughly weekly for longer windows.
  return String(d.getDate());
}

export function DietChart() {
  const [window, setWindow] = useState<KcalWindow>("7d");
  const { data } = useKcalSeries(window);
  const points = data?.points ?? [];
  const caption = buildDietCaption(points);

  const target = points.find((p) => p.target !== null)?.target ?? 0;
  const rawYMax = Math.max(target * 1.34, ...points.map((p) => p.kcal), 1);
  const ticks = tickValues(rawYMax);
  const yMax = ticks[ticks.length - 1] ?? rawYMax;
  const yFor = (v: number) => PT + (H - PT - PB) * (1 - v / yMax);
  const plotW = W - PL - PR;
  const xFor = (i: number) =>
    PL + plotW * ((i + 0.5) / Math.max(points.length, 1));
  const barW = points.length > 0 ? (plotW / points.length) * 0.55 : 0;
  const targetY = yFor(target);

  const [activeIdx, setActiveIdx] = useState<number | null>(null);
  const wrapRef = useRef<HTMLDivElement | null>(null);

  // Close tooltip on outside tap / Escape.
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

  // Sparser x-axis labels for longer windows.
  const xLabelStep =
    window === "7d" ? 1 : window === "30d" ? 5 : window === "90d" ? 10 : 1;

  const active: KcalPoint | null =
    activeIdx !== null && activeIdx < points.length ? points[activeIdx] : null;

  return (
    <section className="mb-6">
      <header className="flex justify-between items-baseline mb-2">
        <h2 className="text-xs uppercase tracking-wide text-text-dim">Diet</h2>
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
      <p className="font-serif italic text-sm text-text-muted mb-3">
        {caption.empty ? (
          caption.text
        ) : (
          <>
            <span className="not-italic font-medium text-text-secondary">
              {caption.text}
            </span>
            {caption.aside && (
              <span className="text-text-dim"> {caption.aside}</span>
            )}
          </>
        )}
      </p>

      {!caption.empty && points.length > 0 && (
        <div ref={wrapRef} className="relative">
          <svg
            viewBox={`0 0 ${W} ${H}`}
            className="w-full h-52"
            preserveAspectRatio="none"
            role="img"
            aria-label={TITLES[window]}
          >
            {/* Gridlines + y-axis labels */}
            <g data-testid="kcal-y-axis">
              {ticks.map((t) => (
                <g key={t}>
                  <line
                    x1={PL}
                    x2={W - PR}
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
                    {t === 0 ? "0" : `${Math.round(t / 100) * 100}`}
                  </text>
                </g>
              ))}
            </g>

            {/* Bars */}
            <g data-testid="kcal-bars">
              {points.map((p, i) => {
                const cx = xFor(i);
                const x = cx - barW / 2;
                const missing = p.kcal === 0;
                const bh = missing
                  ? (H - PT - PB) * 0.1
                  : H - PB - yFor(p.kcal);
                const by = missing ? H - PB - bh : yFor(p.kcal);
                const isActive = activeIdx === i;
                return (
                  <g key={p.date}>
                    <rect
                      x={x}
                      y={by}
                      width={barW}
                      height={Math.max(2, bh)}
                      rx={2}
                      data-missing={missing ? "true" : "false"}
                      className={
                        missing
                          ? "fill-bg-chip stroke-border-default"
                          : isActive
                            ? "fill-text-primary"
                            : "fill-text-secondary"
                      }
                      strokeDasharray={missing ? "2 2" : undefined}
                    />
                    {/* Wide invisible hit-target so taps/hovers register reliably even on thin bars. */}
                    <rect
                      x={cx - plotW / Math.max(points.length, 1) / 2}
                      y={PT}
                      width={plotW / Math.max(points.length, 1)}
                      height={H - PT - PB}
                      fill="transparent"
                      style={{ cursor: "pointer" }}
                      onMouseEnter={() => setActiveIdx(i)}
                      onMouseLeave={() => setActiveIdx(null)}
                      onClick={() =>
                        setActiveIdx((cur) => (cur === i ? null : i))
                      }
                    />
                  </g>
                );
              })}
            </g>

            {/* Target line */}
            {target > 0 && (
              <>
                <line
                  data-testid="kcal-target-line"
                  x1={PL}
                  x2={W - PR}
                  y1={targetY}
                  y2={targetY}
                  stroke="currentColor"
                  strokeDasharray="4 3"
                  strokeWidth={1.5}
                  className="text-accent-gold"
                />
                <text
                  x={PL + 4}
                  y={targetY - 4}
                  className="fill-accent-gold text-[10px] font-medium"
                >
                  target · {Math.round(target).toLocaleString()}
                </text>
              </>
            )}

            {/* X-axis labels */}
            <g data-testid="kcal-x-axis">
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

          {/* Tooltip overlay */}
          {active && activeIdx !== null && (
            <div
              data-testid="kcal-tooltip"
              role="tooltip"
              className="pointer-events-none absolute z-10 -translate-x-1/2 -translate-y-full rounded-md border border-border-default bg-bg-card px-3 py-2 text-xs shadow-floating"
              style={{
                left: `${(xFor(activeIdx) / W) * 100}%`,
                top: `${(yFor(active.kcal === 0 ? 0 : active.kcal) / H) * 100}%`,
                marginTop: -8,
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
                {active.kcal === 0
                  ? "No meals logged"
                  : `${Math.round(active.kcal).toLocaleString()} kcal`}
              </div>
              {active.target !== null && active.kcal > 0 && (
                <div className="text-text-dim">
                  {active.kcal <= active.target
                    ? `${Math.round(active.target - active.kcal).toLocaleString()} under target`
                    : `${Math.round(active.kcal - active.target).toLocaleString()} over target`}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
