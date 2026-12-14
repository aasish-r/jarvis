import {
  useMemo,
  useState,
  type KeyboardEvent,
  type PointerEvent,
} from "react";
import { useMeasuredWidth } from "../../hooks/useMeasuredWidth";
import {
  chartStats,
  dayNumber,
  formatDay,
  formatTick,
  formatValue,
  formatWeekdayDay,
  movingAverage7,
  niceTicks,
} from "../../lib/healthChart";
import { todayLocalIso } from "../../lib/dates";
import { Text } from "../../ui";
import type { HealthCardChart, HealthChartPoint } from "../../types/healthPage";

/**
 * The one chart on a Health card (#555, honest in #576). It measures its own
 * width and draws at true proportions (no stretching), with a date axis, the
 * low, high and latest readings, the target as a labelled dashed line and, for
 * a line, the 7-day average over the raw days. Hover or arrow keys read one
 * day. On a card, click or Enter opens it large (`onOpen`); in the dialog
 * (`large`) it is simply taller. Colours are `ui` tokens (class names).
 */
const PAD = { top: 12, right: 8, bottom: 22, left: 40 };
const CARD_HEIGHT = 132;
const LARGE_HEIGHT = 300;
const MIN_PLOT = 40;

interface Layout {
  width: number;
  height: number;
  left: number;
  right: number;
  top: number;
  bottom: number;
}

function values(points: HealthChartPoint[]): number[] {
  return points.flatMap((p) => (p.y === null ? [] : [p.y]));
}

/** The span a y scale needs: a line floats near its data, bars sit on zero. */
function yScale(
  points: HealthChartPoint[],
  target: number | null,
  zeroBased: boolean,
  box: Layout,
) {
  const all = [...values(points), ...(target === null ? [] : [target])];
  let lo = all.length ? Math.min(...all) : 0;
  let hi = all.length ? Math.max(...all) : 1;
  if (zeroBased) lo = Math.min(0, lo);
  else {
    const pad = (hi - lo || 1) * 0.1;
    lo -= pad;
    hi += pad;
  }
  const { ticks, lo: tLo, hi: tHi } = niceTicks(lo, hi, 3);
  const plotH = box.height - box.top - box.bottom;
  return {
    ticks,
    y: (v: number) => box.top + ((tHi - v) / (tHi - tLo)) * plotH,
  };
}

function readoutFor(
  chart: HealthCardChart,
  point: HealthChartPoint,
  ma: number | null,
): string {
  const { form, unit } = chart;
  if (form === "heatmap") {
    const label = formatWeekdayDay(point.x);
    return point.y === null || point.y === 0
      ? `${label}: no exercise`
      : `${label}: ${formatValue(point.y, unit)}`;
  }
  const day =
    form === "weekly_bars"
      ? `Week of ${formatDay(point.x)}`
      : form === "cycle_lengths"
        ? `Cycle from ${formatDay(point.x)}`
        : formatDay(point.x);
  if (point.y === null) return `${day}: not logged`;
  const base = `${day}: ${formatValue(point.y, unit)}`;
  return form === "line" && ma !== null
    ? `${base} · 7-day average ${formatValue(ma, unit)}`
    : base;
}

function TargetLine({
  y,
  box,
  label,
}: {
  y: number;
  box: Layout;
  label: string;
}) {
  return (
    <>
      <line
        data-testid="chart-target"
        x1={box.left}
        x2={box.width - box.right}
        y1={y}
        y2={y}
        className="stroke-text-muted"
        strokeWidth={1}
        strokeDasharray="4 3"
      />
      <text
        x={box.width - box.right}
        y={y - 4}
        textAnchor="end"
        className="fill-text-muted text-xs"
      >
        {label}
      </text>
    </>
  );
}

function YAxis({
  ticks,
  y,
  unit,
  box,
}: {
  ticks: number[];
  y: (v: number) => number;
  unit: string | null;
  box: Layout;
}) {
  return (
    <>
      {ticks.map((t) => (
        <g key={t}>
          <line
            x1={box.left}
            x2={box.width - box.right}
            y1={y(t)}
            y2={y(t)}
            className="stroke-border-subtle"
            strokeWidth={1}
          />
          <text
            x={box.left - 6}
            y={y(t) + 4}
            textAnchor="end"
            className="fill-text-muted text-xs"
          >
            {formatTick(t, unit)}
          </text>
        </g>
      ))}
    </>
  );
}

function XAxis({
  points,
  xAt,
  box,
}: {
  points: HealthChartPoint[];
  xAt: (index: number) => number;
  box: Layout;
}) {
  if (points.length === 0) return null;
  const last = points.length - 1;
  const picks =
    last === 0
      ? [0]
      : box.width >= 360 && last > 1
        ? [0, last >> 1, last]
        : [0, last];
  return (
    <>
      {picks.map((index, n) => (
        <text
          key={index}
          x={xAt(index)}
          y={box.height - 6}
          textAnchor={
            n === 0 ? "start" : n === picks.length - 1 ? "end" : "middle"
          }
          className="fill-text-muted text-xs"
        >
          {formatDay(points[index].x)}
        </text>
      ))}
    </>
  );
}

/**
 * The index of the point the picked day falls on: the point whose `x` is the
 * day, or for weekly bars the week (x = its first day) containing it. Cycle
 * lengths are never marked. -1 when the range does not cover the day.
 */
function markedIndex(chart: HealthCardChart, day: string): number {
  const { form, points } = chart;
  if (form === "cycle_lengths") return -1;
  if (form === "weekly_bars") {
    const d = dayNumber(day);
    return points.findIndex((p) => {
      const start = dayNumber(p.x);
      return d >= start && d < start + 7;
    });
  }
  return points.findIndex((p) => p.x === day);
}

interface PlotProps {
  chart: HealthCardChart;
  box: Layout;
  active: number | null;
  marked: number;
  ma: (number | null)[];
}

function LinePlot({ chart, box, active, marked, ma }: PlotProps) {
  const { points } = chart;
  const { ticks, y } = yScale(points, chart.target, false, box);
  const first = dayNumber(points[0].x);
  const span = Math.max(dayNumber(points[points.length - 1].x) - first, 1);
  const plotW = box.width - box.left - box.right;
  const xAt = (i: number) =>
    points.length === 1
      ? box.left + plotW / 2
      : box.left + ((dayNumber(points[i].x) - first) / span) * plotW;
  const avgPath = points
    .flatMap((_, i) =>
      ma[i] === null ? [] : [`${xAt(i)},${y(ma[i] as number)}`],
    )
    .join(" ");
  return (
    <>
      <YAxis ticks={ticks} y={y} unit={chart.unit} box={box} />
      {chart.target !== null ? (
        <TargetLine
          y={y(chart.target)}
          box={box}
          label={`Target ${formatValue(chart.target, chart.unit)}`}
        />
      ) : null}
      {points.map((p, i) =>
        p.y === null ? null : (
          <circle
            key={`${p.x}-${i}`}
            cx={xAt(i)}
            cy={y(p.y)}
            r={i === active || i === marked ? 4 : 2}
            className={
              i === active || i === marked
                ? "fill-accent-umber"
                : "fill-accent-gold"
            }
          />
        ),
      )}
      {avgPath ? (
        <polyline
          data-testid="chart-average"
          points={avgPath}
          fill="none"
          className="stroke-accent-umber"
          strokeWidth={2}
          strokeLinejoin="round"
        />
      ) : null}
      {active !== null ? (
        <line
          x1={xAt(active)}
          x2={xAt(active)}
          y1={box.top}
          y2={box.height - box.bottom}
          className="stroke-text-nontext"
          strokeWidth={1}
        />
      ) : null}
      <XAxis points={points} xAt={xAt} box={box} />
    </>
  );
}

function BarsPlot({
  chart,
  box,
  active,
  marked,
  labels,
}: Omit<PlotProps, "ma"> & { labels: boolean }) {
  const { points } = chart;
  const { ticks, y } = yScale(points, chart.target, true, box);
  const n = Math.max(points.length, 1);
  const plotW = box.width - box.left - box.right;
  const slot = plotW / n;
  const bw = Math.max(slot * 0.7, 2);
  const base = y(0);
  const xAt = (i: number) => box.left + i * slot + slot / 2;
  return (
    <>
      <YAxis ticks={ticks} y={y} unit={chart.unit} box={box} />
      {points.map((p, i) => {
        if (p.y === null) return null;
        const top = y(p.y);
        return (
          <g key={`${p.x}-${i}`}>
            <rect
              x={box.left + i * slot + (slot - bw) / 2}
              y={Math.min(top, base)}
              width={bw}
              height={Math.max(Math.abs(base - top), 1)}
              rx={1}
              className={
                i === active || i === marked
                  ? "fill-accent-umber"
                  : "fill-accent-gold"
              }
            />
            {labels ? (
              <text
                x={xAt(i)}
                y={top - 3}
                textAnchor="middle"
                className="fill-text-secondary text-xs"
              >
                {p.y}
              </text>
            ) : null}
          </g>
        );
      })}
      {chart.target !== null ? (
        <TargetLine
          y={y(chart.target)}
          box={box}
          label={`Target ${formatValue(chart.target, chart.unit)}`}
        />
      ) : null}
      <XAxis points={points} xAt={xAt} box={box} />
    </>
  );
}

const HEAT_LEFT = 30;
const HEAT_TOP = 4;
const MAX_CELL = 22;

/** The heatmap's cell size follows the measured width, so squares stay square. */
function heatLayout(chart: HealthCardChart, width: number) {
  const cols =
    Math.max(...chart.points.map((p, i) => p.col ?? Math.floor(i / 7)), 0) + 1;
  const cell = Math.min(Math.floor((width - HEAT_LEFT) / cols), MAX_CELL);
  return { cols, cell, height: HEAT_TOP + cell * 7 };
}

function HeatPlot({
  chart,
  cell,
  active,
  marked,
  onHover,
}: {
  chart: HealthCardChart;
  cell: number;
  active: number | null;
  marked: number;
  onHover: (index: number | null) => void;
}) {
  const max = Math.max(...values(chart.points), 1);
  return (
    <>
      {["Mon", "Wed", "Fri"].map((label, i) => (
        <text
          key={label}
          x={0}
          y={HEAT_TOP + (i * 2 + 0.5) * cell + 4}
          className="fill-text-muted text-xs"
        >
          {label}
        </text>
      ))}
      {chart.points.map((p, i) => {
        const col = p.col ?? Math.floor(i / 7);
        const row = p.row ?? i % 7;
        const level = p.y === null ? 0 : p.y / max;
        const empty = p.y === null || p.y === 0;
        return (
          <rect
            key={`${p.x}-${i}`}
            data-testid="heat-cell"
            x={HEAT_LEFT + col * cell + 1}
            y={HEAT_TOP + row * cell + 1}
            width={cell - 2}
            height={cell - 2}
            rx={2}
            className={
              i === active || i === marked
                ? "fill-accent-umber"
                : empty
                  ? "fill-bg-chip"
                  : "fill-accent-gold"
            }
            opacity={
              empty || i === active || i === marked ? 1 : 0.35 + 0.65 * level
            }
            onPointerEnter={() => onHover(i)}
            onPointerLeave={() => onHover(null)}
          />
        );
      })}
    </>
  );
}

export interface HealthCardChartProps {
  chart: HealthCardChart;
  /** The card's title, for the accessible name. */
  title: string;
  /** On a card: click or Enter opens the chart large. Absent in the dialog. */
  onOpen?: () => void;
  /** The picked day (ISO) to mark in umber; today when absent. */
  day?: string;
  /** The dialog's taller drawing. */
  large?: boolean;
  /** Replaces the range label (the dialog shows its own range control). */
  hideRangeLabel?: boolean;
}

export function HealthCardChartView({
  chart,
  title,
  day,
  onOpen,
  large = false,
  hideRangeLabel = false,
}: HealthCardChartProps) {
  const [ref, width] = useMeasuredWidth<HTMLDivElement>(320);
  const [active, setActive] = useState<number | null>(null);
  const { form, points } = chart;
  const isHeat = form === "heatmap";
  const isLine = form === "line";
  const marked = markedIndex(chart, day ?? todayLocalIso());

  const ma = useMemo(
    () =>
      isLine
        ? points.some((p) => p.ma7 !== undefined)
          ? points.map((p) => p.ma7 ?? null)
          : movingAverage7(points)
        : [],
    [isLine, points],
  );
  const stats = useMemo(
    () => (isHeat ? null : chartStats(points)),
    [isHeat, points],
  );

  const heat = isHeat ? heatLayout(chart, width) : null;
  const height = heat ? heat.height : large ? LARGE_HEIGHT : CARD_HEIGHT;
  const box: Layout = {
    width,
    height,
    left: PAD.left,
    right: PAD.right,
    top: PAD.top,
    bottom: PAD.bottom,
  };
  const plotW = Math.max(width - PAD.left - PAD.right, MIN_PLOT);

  /** The reading nearest the pointer, on the date or slot axis. */
  const indexAt = (clientX: number, left: number): number | null => {
    if (isHeat || points.length === 0) return null;
    const x = clientX - left - PAD.left;
    if (isLine) {
      const first = dayNumber(points[0].x);
      const span = Math.max(dayNumber(points[points.length - 1].x) - first, 1);
      const day = first + (x / plotW) * span;
      let best: number | null = null;
      points.forEach((p, i) => {
        if (p.y === null) return;
        if (
          best === null ||
          Math.abs(dayNumber(p.x) - day) <
            Math.abs(dayNumber(points[best].x) - day)
        )
          best = i;
      });
      return best;
    }
    return Math.min(
      points.length - 1,
      Math.max(0, Math.floor((x / plotW) * points.length)),
    );
  };

  const onPointerMove = (event: PointerEvent<SVGSVGElement>) => {
    const rect = event.currentTarget.getBoundingClientRect();
    setActive(indexAt(event.clientX, rect.left));
  };

  const step = (from: number | null, dir: 1 | -1): number | null => {
    if (points.length === 0) return null;
    let i = from === null ? (dir === 1 ? -1 : points.length) : from;
    for (i += dir; i >= 0 && i < points.length; i += dir) {
      if (isLine ? points[i].y !== null : true) return i;
    }
    return from;
  };

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === "ArrowRight") {
      event.preventDefault();
      setActive(step(active, 1));
    } else if (event.key === "ArrowLeft") {
      event.preventDefault();
      setActive(step(active, -1));
    } else if (event.key === "Home") {
      event.preventDefault();
      setActive(step(null, 1));
    } else if (event.key === "End") {
      event.preventDefault();
      setActive(step(null, -1));
    } else if (event.key === "Enter" && onOpen) {
      event.preventDefault();
      onOpen();
    }
  };

  const activePoint = active !== null ? points[active] : undefined;
  const readout = activePoint
    ? readoutFor(chart, activePoint, ma[active as number] ?? null)
    : "";

  const label = onOpen
    ? `${title} chart, ${chart.range_label}. Press Enter to open it large.`
    : `${title} chart, ${chart.range_label}. Use the left and right arrow keys to read each day.`;

  return (
    <div className="space-y-1">
      {hideRangeLabel ? null : (
        <Text variant="micro" tone="dim">
          {chart.range_label}
        </Text>
      )}
      <div
        ref={ref}
        role={onOpen ? "button" : "group"}
        tabIndex={0}
        aria-label={label}
        onKeyDown={onKeyDown}
        onClick={onOpen}
        onBlur={() => setActive(null)}
        onPointerLeave={() => setActive(null)}
        className={onOpen ? "cursor-pointer" : undefined}
      >
        <svg
          role="img"
          aria-label={`${chart.range_label} chart`}
          width={width}
          height={height}
          viewBox={`0 0 ${width} ${height}`}
          className="block max-w-full"
          onPointerMove={isHeat ? undefined : onPointerMove}
        >
          {points.length === 0 ? null : isLine ? (
            <LinePlot
              chart={chart}
              box={box}
              active={active}
              marked={marked}
              ma={ma}
            />
          ) : isHeat && heat ? (
            <HeatPlot
              chart={chart}
              cell={heat.cell}
              active={active}
              marked={marked}
              onHover={setActive}
            />
          ) : (
            <BarsPlot
              chart={chart}
              box={box}
              active={active}
              marked={marked}
              labels={form === "cycle_lengths"}
            />
          )}
        </svg>
      </div>
      <p
        data-testid="chart-readout"
        aria-live="polite"
        className="min-h-5 text-body-sm text-text-secondary"
      >
        {readout}
      </p>
      {stats ? (
        <p
          data-testid="chart-stats"
          className="flex flex-wrap gap-x-4 text-body-sm text-text-muted"
        >
          <span>
            Low {formatValue(stats.low.y, chart.unit)} ·{" "}
            {formatDay(stats.low.x)}
          </span>
          <span>
            High {formatValue(stats.high.y, chart.unit)} ·{" "}
            {formatDay(stats.high.x)}
          </span>
          <span>
            Latest {formatValue(stats.latest.y, chart.unit)} ·{" "}
            {formatDay(stats.latest.x)}
          </span>
        </p>
      ) : null}
    </div>
  );
}
