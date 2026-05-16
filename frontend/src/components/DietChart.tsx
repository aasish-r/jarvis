import { useState } from "react";
import { useKcalSeries } from "../hooks/useKcalSeries";
import { buildDietCaption } from "../lib/buildDietCaption";
import type { KcalWindow } from "../types/api";

const WINDOWS: KcalWindow[] = ["7d", "30d", "90d"];
const W = 520;
const H = 200;
const PT = 24;
const PB = 28;
const PL = 36;
const PR = 8;

const TITLES: Record<KcalWindow, string> = {
  "7d": "Eaten vs target this week",
  "30d": "Eaten vs target last 30 days",
  "90d": "Eaten vs target last 90 days",
};

export function DietChart() {
  const [window, setWindow] = useState<KcalWindow>("7d");
  const { data } = useKcalSeries(window);
  const points = data?.points ?? [];
  const caption = buildDietCaption(points);

  const target = points.find((p) => p.target !== null)?.target ?? 0;
  const yMax = Math.max(target * 1.34, ...points.map((p) => p.kcal), 1);
  const yFor = (v: number) => PT + (H - PT - PB) * (1 - v / yMax);
  const plotW = W - PL - PR;
  const xFor = (i: number) =>
    PL + plotW * ((i + 0.5) / Math.max(points.length, 1));
  const barW = points.length > 0 ? (plotW / points.length) * 0.55 : 0;
  const targetY = yFor(target);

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
        <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-48">
          <g data-testid="kcal-bars">
            {points.map((p, i) => {
              const x = xFor(i) - barW / 2;
              const missing = p.kcal === 0;
              const bh = missing ? (H - PT - PB) * 0.1 : (H - PB) - yFor(p.kcal);
              const by = missing ? H - PB - bh : yFor(p.kcal);
              return (
                <rect
                  key={p.date}
                  x={x}
                  y={by}
                  width={barW}
                  height={Math.max(2, bh)}
                  rx={2}
                  data-missing={missing ? "true" : "false"}
                  className={
                    missing
                      ? "fill-bg-chip stroke-border-default"
                      : "fill-text-secondary"
                  }
                  strokeDasharray={missing ? "2 2" : undefined}
                />
              );
            })}
          </g>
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
        </svg>
      )}
    </section>
  );
}
