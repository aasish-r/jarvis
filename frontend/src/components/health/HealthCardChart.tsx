import { Text } from "../../ui";
import type { HealthCardChart, HealthChartPoint } from "../../types/healthPage";

/**
 * The one chart on a Health card (#555). Five forms, all drawn from the card's
 * own points; the range is written at the chart's left. Colours are `ui`
 * tokens only (class names), the target is always a dashed line.
 */
const W = 240;
const H = 64;
const PAD = 4;

function values(points: HealthChartPoint[]): number[] {
  return points.flatMap((p) => (p.y === null ? [] : [p.y]));
}

function scale(
  points: HealthChartPoint[],
  target: number | null,
  zeroBased: boolean,
) {
  const vs = [...values(points), ...(target === null ? [] : [target])];
  let lo = vs.length ? Math.min(...vs) : 0;
  let hi = vs.length ? Math.max(...vs) : 1;
  if (zeroBased) lo = Math.min(0, lo);
  if (hi === lo) hi = lo + 1;
  return (v: number) => H - PAD - ((v - lo) / (hi - lo)) * (H - PAD * 2);
}

function TargetLine({ y }: { y: number }) {
  return (
    <line
      data-testid="chart-target"
      x1={0}
      x2={W}
      y1={y}
      y2={y}
      className="stroke-text-muted"
      strokeWidth={1}
      strokeDasharray="3 3"
    />
  );
}

function Line({ chart }: { chart: HealthCardChart }) {
  const y = scale(chart.points, chart.target, false);
  const n = chart.points.length;
  const x = (i: number) =>
    n <= 1 ? W / 2 : PAD + (i / (n - 1)) * (W - PAD * 2);
  const pts = chart.points.flatMap((p, i) =>
    p.y === null ? [] : [`${x(i)},${y(p.y)}`],
  );
  return (
    <>
      {chart.target !== null && <TargetLine y={y(chart.target)} />}
      <polyline
        points={pts.join(" ")}
        fill="none"
        className="stroke-accent-gold"
        strokeWidth={1.5}
      />
      {chart.points.map((p, i) =>
        p.y !== null && (p.highlight || i === n - 1) ? (
          <circle
            key={p.x}
            cx={x(i)}
            cy={y(p.y)}
            r={2.5}
            className="fill-accent-gold"
          />
        ) : null,
      )}
    </>
  );
}

function Bars({ chart, labels }: { chart: HealthCardChart; labels?: boolean }) {
  const y = scale(chart.points, chart.target, true);
  const n = Math.max(chart.points.length, 1);
  const slot = (W - PAD * 2) / n;
  const bw = Math.max(slot * 0.7, 2);
  const base = y(0);
  return (
    <>
      {chart.points.map((p, i) => {
        if (p.y === null) return null;
        const top = y(p.y);
        return (
          <g key={`${p.x}-${i}`}>
            <rect
              x={PAD + i * slot + (slot - bw) / 2}
              y={Math.min(top, base)}
              width={bw}
              height={Math.max(Math.abs(base - top), 1)}
              rx={1}
              className={
                p.highlight ? "fill-accent-gold" : "fill-accent-gold-soft"
              }
            />
            {labels && (
              <text
                x={PAD + i * slot + slot / 2}
                y={top - 2}
                textAnchor="middle"
                className="fill-text-secondary text-tiny"
              >
                {p.y}
              </text>
            )}
          </g>
        );
      })}
      {chart.target !== null && <TargetLine y={y(chart.target)} />}
    </>
  );
}

function Heatmap({ chart }: { chart: HealthCardChart }) {
  const cols = 12;
  const rows = 7;
  const cw = (W - PAD * 2) / cols;
  const ch = (H - PAD * 2) / rows;
  const max = Math.max(...values(chart.points), 1);
  return (
    <>
      {chart.points.map((p, i) => {
        const col = p.col ?? Math.floor(i / rows);
        const row = p.row ?? i % rows;
        const level = p.y === null ? 0 : p.y / max;
        return (
          <rect
            key={`${p.x}-${i}`}
            data-testid="heat-cell"
            x={PAD + col * cw + 0.5}
            y={PAD + row * ch + 0.5}
            width={cw - 1}
            height={ch - 1}
            rx={1}
            className={
              p.y === null || p.y === 0
                ? "fill-bg-chip"
                : p.highlight
                  ? "fill-accent-gold"
                  : "fill-accent-gold-soft"
            }
            opacity={p.y === null || p.y === 0 ? 1 : 0.35 + 0.65 * level}
          />
        );
      })}
    </>
  );
}

export function HealthCardChartView({ chart }: { chart: HealthCardChart }) {
  return (
    <div className="flex items-end gap-2">
      <Text variant="micro" tone="dim" className="shrink-0 pb-0.5">
        {chart.range_label}
      </Text>
      <svg
        role="img"
        aria-label={`${chart.range_label} chart`}
        viewBox={`0 0 ${W} ${H}`}
        className="h-16 min-w-0 flex-1"
        preserveAspectRatio="none"
      >
        {chart.form === "line" && <Line chart={chart} />}
        {chart.form === "bars" && <Bars chart={chart} />}
        {chart.form === "weekly_bars" && <Bars chart={chart} />}
        {chart.form === "cycle_lengths" && <Bars chart={chart} labels />}
        {chart.form === "heatmap" && <Heatmap chart={chart} />}
      </svg>
    </div>
  );
}
