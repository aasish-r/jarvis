import { useTimeSeriesScale } from "../hooks/useTimeSeriesScale";
import type { WeightPoint, WeightWindow } from "../types/fitness";
import {
  ChartTooltip,
  HitTargets,
  LineChart,
  WindowToggles,
  XAxisLabels,
  YAxisGrid,
  type AxisTick,
  type XAxisLabel,
} from "./charts/Chart";
import {
  MONTHS,
  formatTooltipDate,
  parseLocalISODate,
  tickValuesAround,
  toLinePath,
} from "./charts/timeSeries";

const WINDOWS: WeightWindow[] = ["30d", "90d", "1y"];
const WIDTH = 480;
const HEIGHT = 200;
const PT = 16;
const PB = 32;
const PL = 40;
const PR = 8;

function xLabelFor(date: string, window: WeightWindow): string {
  const d = parseLocalISODate(date);
  if (window === "1y") return MONTHS[d.getMonth()];
  return `${d.getMonth() + 1}/${d.getDate()}`;
}

function xLabelStep(count: number, window: WeightWindow): number {
  if (count <= 1) return 1;
  if (window === "30d") return Math.max(1, Math.ceil(count / 5));
  return Math.max(1, Math.ceil(count / 6));
}

export interface WeightTrendChartProps {
  points: WeightPoint[];
  window: WeightWindow;
  onWindowChange: (window: WeightWindow) => void;
  empty: boolean;
  title?: string;
  emptyText?: string;
  className?: string;
}

export function WeightTrendChart({
  points,
  window: activeWindow,
  onWindowChange,
  empty,
  title = "Weight",
  emptyText = "Weight shows up here.",
  className = "mb-6",
}: WeightTrendChartProps) {
  const hasPoints = points.length > 0;

  const weights = points.map((p) => p.weight_kg);
  const rawMin = hasPoints ? Math.min(...weights) : 0;
  const rawMax = hasPoints ? Math.max(...weights) : 0;
  const padded = (rawMax - rawMin) * 0.15 || 0.5;
  const { ticks, lo, hi } = tickValuesAround(
    rawMin - padded,
    rawMax + padded,
    4,
  );

  const { activeIdx, setActiveIdx, active, wrapRef, xs, slotWidth, scaleY } =
    useTimeSeriesScale({
      items: points,
      width: WIDTH,
      height: HEIGHT,
      padTop: PT,
      padBottom: PB,
      padLeft: PL,
      padRight: PR,
      xLayout: "point",
    });
  const yFor = scaleY(lo, hi);
  const ys = weights.map(yFor);

  const maSegments = points
    .map((p, i) => ({ p, i }))
    .filter(({ p }) => p.ma7 !== null);
  const maPath = toLinePath(
    maSegments.map(({ i }) => xs[i]),
    maSegments.map(({ p }) => yFor(p.ma7 as number)),
  );

  const step = xLabelStep(points.length, activeWindow);
  const xLabels: XAxisLabel[] = points.flatMap((p, i) => {
    if (i % step !== 0 && i !== points.length - 1) return [];
    return [{ key: p.date, x: xs[i], text: xLabelFor(p.date, activeWindow) }];
  });
  const yTicks: AxisTick[] = ticks.map((t) => ({
    value: t,
    y: yFor(t),
    label: t.toFixed(1),
  }));

  return (
    <section className={className}>
      <header className="flex justify-between items-baseline mb-2">
        <h2 className="text-xs uppercase tracking-wide text-text-dim">
          {title}
        </h2>
        <WindowToggles
          windows={WINDOWS}
          active={activeWindow}
          onChange={onWindowChange}
        />
      </header>

      {empty ? (
        <p className="italic text-sm text-text-dim py-6">{emptyText}</p>
      ) : hasPoints ? (
        <div ref={wrapRef} className="relative">
          <svg
            viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
            className="w-full h-48"
            preserveAspectRatio="none"
            role="img"
            aria-label="Weight over time"
          >
            <YAxisGrid
              testId="weight-y-axis"
              ticks={yTicks}
              left={PL}
              right={WIDTH - PR}
            />

            <LineChart
              testId="weight-line"
              xs={xs}
              ys={ys}
              keys={points.map((p) => p.date)}
              className="text-text-secondary"
              showPoints
              activeIdx={activeIdx}
              pointClassName={(isActive) =>
                isActive ? "fill-text-primary" : "fill-text-secondary"
              }
            />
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

            <HitTargets
              xs={xs}
              keys={points.map((p) => p.date)}
              slotWidth={slotWidth}
              top={PT}
              height={HEIGHT - PT - PB}
              testId="weight-hit"
              onEnter={setActiveIdx}
              onLeave={() => setActiveIdx(null)}
              onClick={(i) => setActiveIdx((cur) => (cur === i ? null : i))}
            />

            <XAxisLabels
              testId="weight-x-axis"
              labels={xLabels}
              y={HEIGHT - PB + 14}
            />
          </svg>

          {active && activeIdx !== null && (
            <ChartTooltip
              testId="weight-tooltip"
              leftPct={(xs[activeIdx] / WIDTH) * 100}
              topPct={(yFor(active.weight_kg) / HEIGHT) * 100}
              marginTop={-10}
            >
              <div className="font-medium text-text-primary">
                {formatTooltipDate(active.date)}
              </div>
              <div className="text-text-secondary">
                {active.weight_kg.toFixed(1)} kg
              </div>
              {active.ma7 !== null && (
                <div className="text-text-dim">
                  7-day avg: {(active.ma7 as number).toFixed(1)} kg
                </div>
              )}
            </ChartTooltip>
          )}
        </div>
      ) : null}
    </section>
  );
}
