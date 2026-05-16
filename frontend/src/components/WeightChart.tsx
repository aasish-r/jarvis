import { useState } from "react";
import { useWeightSeries } from "../hooks/useWeightSeries";
import type { WeightWindow } from "../types/api";

const WINDOWS: WeightWindow[] = ["30d", "90d", "1y"];
const WIDTH = 480;
const HEIGHT = 160;
const PADDING = 24;

export function WeightChart() {
  const [window, setWindow] = useState<WeightWindow>("30d");
  const { data, isLoading } = useWeightSeries(window);
  const points = data?.points ?? [];

  const empty = !isLoading && points.length === 0;
  const hasPoints = points.length > 0;
  // With a single point, place it in the horizontal center; otherwise spread evenly.
  const xs = points.map((_, i) =>
    points.length === 1
      ? WIDTH / 2
      : PADDING + (i * (WIDTH - 2 * PADDING)) / (points.length - 1),
  );
  const weights = points.map((p) => p.weight_kg);
  const min = Math.min(...weights, Infinity);
  const max = Math.max(...weights, -Infinity);
  const range = max - min || 1;
  const yFor = (w: number) => HEIGHT - PADDING - ((w - min) / range) * (HEIGHT - 2 * PADDING);

  const linePath = points.map((p, i) => `${i === 0 ? "M" : "L"} ${xs[i]} ${yFor(p.weight_kg)}`).join(" ");
  const maPoints = points.filter((p) => p.ma7 !== null);
  const maPath = maPoints
    .map((p, i) => `${i === 0 ? "M" : "L"} ${xs[points.indexOf(p)]} ${yFor(p.ma7 as number)}`)
    .join(" ");

  return (
    <section className="mb-6">
      <header className="flex justify-between items-baseline mb-2">
        <h2 className="text-xs uppercase tracking-wide text-text-dim">Weight</h2>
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
        <p className="italic text-sm text-text-dim py-6">Weight shows up here.</p>
      ) : hasPoints ? (
        <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} className="w-full h-40">
          <path data-testid="weight-line" d={linePath} fill="none" stroke="currentColor" strokeWidth={1.25} className="text-text-secondary" />
          {points.map((p, i) => (
            <circle
              key={p.date}
              cx={xs[i]}
              cy={yFor(p.weight_kg)}
              r={2.5}
              className="fill-text-secondary"
            />
          ))}
          {maPath && (
            <path data-testid="weight-ma7" d={maPath} fill="none" stroke="currentColor" strokeWidth={1.5} className="text-accent-gold" />
          )}
        </svg>
      ) : null}
    </section>
  );
}
