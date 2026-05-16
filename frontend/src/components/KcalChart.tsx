import { useState } from "react";
import { useKcalSeries } from "../hooks/useKcalSeries";
import type { KcalWindow } from "../types/api";

const WINDOWS: KcalWindow[] = ["7d", "30d", "90d"];
const W = 480;
const H = 160;
const P = 24;

export function KcalChart() {
  const [window, setWindow] = useState<KcalWindow>("7d");
  const { data, isLoading } = useKcalSeries(window);
  const points = data?.points ?? [];
  const empty = !isLoading && points.length === 0;
  const hasPoints = points.length > 0;

  const target = points.find((p) => p.target !== null)?.target ?? 0;
  const max = Math.max(target, ...points.map((p) => p.kcal), 1);
  const yScale = (v: number) => H - P - (v / max) * (H - 2 * P);
  const barW = points.length > 0 ? (W - 2 * P) / points.length - 2 : 0;
  const targetY = yScale(target);

  const cumMax = Math.max(...points.map((p) => Math.abs(p.deficit_cum)), 1);
  const cumScale = (v: number) => H - P - (v / cumMax) * (H - 2 * P);
  const cumPath = points
    .map((p, i) => {
      const x = P + i * ((W - 2 * P) / Math.max(1, points.length - 1));
      return `${i === 0 ? "M" : "L"} ${x} ${cumScale(p.deficit_cum)}`;
    })
    .join(" ");

  return (
    <section className="mb-6">
      <header className="flex justify-between items-baseline mb-2">
        <h2 className="text-xs uppercase tracking-wide text-text-dim">Calories</h2>
        <div className="flex gap-1 text-xs">
          {WINDOWS.map((w) => (
            <button
              key={w}
              onClick={() => setWindow(w)}
              className={window === w ? "text-text-primary" : "text-text-dim hover:text-text-secondary"}
            >
              {w}
            </button>
          ))}
        </div>
      </header>
      {empty ? (
        <p className="italic text-sm text-text-dim py-6">Calories show up here.</p>
      ) : hasPoints ? (
        <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-40">
          <g data-testid="kcal-bars">
            {points.map((p, i) => {
              const x = P + i * ((W - 2 * P) / Math.max(1, points.length));
              const missing = p.kcal === 0;
              return (
                <rect
                  key={p.date}
                  x={x}
                  y={yScale(p.kcal)}
                  width={barW}
                  height={Math.max(0, H - P - yScale(p.kcal))}
                  data-missing={missing ? "true" : "false"}
                  className={missing ? "fill-bg-chip" : "fill-text-secondary"}
                  strokeDasharray={missing ? "2 2" : ""}
                />
              );
            })}
          </g>
          {target > 0 && (
            <line
              data-testid="kcal-target-line"
              x1={P}
              x2={W - P}
              y1={targetY}
              y2={targetY}
              stroke="currentColor"
              strokeDasharray="3 3"
              className="text-accent-gold"
            />
          )}
          <path
            data-testid="kcal-deficit-cum"
            d={cumPath}
            fill="none"
            stroke="currentColor"
            strokeWidth={1.25}
            className="text-accent-gold/60"
          />
        </svg>
      ) : null}
    </section>
  );
}
