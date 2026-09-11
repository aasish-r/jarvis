import type { ViewComponentProps } from "./registry";

export interface WeightTrendPoint {
  date: string;
  weight_kg: number;
  ma7?: number | null;
}

export interface WeightTrendPayload extends Record<string, unknown> {
  window?: string;
  points: WeightTrendPoint[];
}

const WIDTH = 320;
const HEIGHT = 96;
const PAD = 10;

function localDate(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, (m ?? 1) - 1, d ?? 1).toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
  });
}

export function WeightTrendView({
  payload,
}: ViewComponentProps<WeightTrendPayload>) {
  const points = payload.points ?? [];
  if (points.length === 0) {
    return <p className="text-sm italic text-text-dim">No weight logged yet.</p>;
  }

  const weights = points.map((p) => p.weight_kg);
  const min = Math.min(...weights);
  const max = Math.max(...weights);
  const span = max - min || 1;
  const xFor = (i: number) =>
    points.length === 1
      ? WIDTH / 2
      : PAD + (i * (WIDTH - 2 * PAD)) / (points.length - 1);
  const yFor = (w: number) =>
    PAD + (HEIGHT - 2 * PAD) * (1 - (w - min) / span);
  const line = points
    .map((p, i) => `${i === 0 ? "M" : "L"} ${xFor(i)} ${yFor(p.weight_kg)}`)
    .join(" ");

  const latest = points[points.length - 1];
  const delta = latest.weight_kg - points[0].weight_kg;

  return (
    <section data-testid="weight-trend-view" className="space-y-3">
      <header className="flex items-baseline justify-between">
        <h3 className="text-xs uppercase tracking-wide text-text-dim">
          Weight trend
        </h3>
        <span className="text-sm text-text-primary">
          {latest.weight_kg.toFixed(1)} kg
        </span>
      </header>
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        className="h-24 w-full"
        preserveAspectRatio="none"
        role="img"
        aria-label="Weight over time"
      >
        <path
          data-testid="weight-trend-line"
          d={line}
          fill="none"
          stroke="currentColor"
          strokeWidth={1.5}
          className="text-text-secondary"
        />
      </svg>
      <div className="flex flex-wrap items-center gap-2 text-[11px] text-text-dim">
        <span>
          {delta <= 0 ? "Down" : "Up"} {Math.abs(delta).toFixed(1)} kg across{" "}
          {points.length} {points.length === 1 ? "entry" : "entries"}
        </span>
        <span>{localDate(latest.date)}</span>
      </div>
      <ul className="space-y-1">
        {points.slice(-3).reverse().map((point) => (
          <li
            key={point.date}
            className="flex items-baseline justify-between rounded-md border border-border-subtle bg-bg-card px-3 py-1.5 text-sm"
          >
            <span className="text-text-primary">
              {point.weight_kg.toFixed(1)} kg
            </span>
            <span className="text-[11px] text-text-dim">
              {localDate(point.date)}
              {typeof point.ma7 === "number"
                ? ` · avg ${point.ma7.toFixed(1)}`
                : ""}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}
