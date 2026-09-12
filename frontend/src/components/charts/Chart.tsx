import type { ReactNode } from "react";
import { toLinePath } from "./timeSeries";

/** Window ("7d"/"30d"/"90d"…) toggle row shared by the cartesian charts. */
export function WindowToggles<W extends string>({
  windows,
  active,
  onChange,
}: {
  windows: readonly W[];
  active: W;
  onChange: (window: W) => void;
}) {
  return (
    <div className="flex gap-1 text-xs">
      {windows.map((w) => (
        <button
          key={w}
          onClick={() => onChange(w)}
          className={
            active === w
              ? "text-text-primary"
              : "text-text-dim hover:text-text-secondary"
          }
        >
          {w}
        </button>
      ))}
    </div>
  );
}

export interface AxisTick {
  key?: string;
  value: number;
  y: number;
  label: ReactNode;
}

/** Gridlines + y-axis labels for one axis group. */
export function YAxisGrid({
  testId,
  ticks,
  left,
  right,
}: {
  testId: string;
  ticks: AxisTick[];
  left: number;
  right: number;
}) {
  return (
    <g data-testid={testId}>
      {ticks.map((t) => (
        <g key={t.key ?? t.value}>
          <line
            x1={left}
            x2={right}
            y1={t.y}
            y2={t.y}
            stroke="currentColor"
            strokeWidth={1}
            className="text-border-subtle"
          />
          <text
            x={left - 6}
            y={t.y + 3}
            textAnchor="end"
            className="fill-text-dim text-tiny"
          >
            {t.label}
          </text>
        </g>
      ))}
    </g>
  );
}

export interface XAxisLabel {
  key: string;
  x: number;
  text: string;
}

export function XAxisLabels({
  testId,
  labels,
  y,
}: {
  testId: string;
  labels: XAxisLabel[];
  y: number;
}) {
  return (
    <g data-testid={testId}>
      {labels.map((l) => (
        <text
          key={l.key}
          x={l.x}
          y={y}
          textAnchor="middle"
          className="fill-text-dim text-tiny"
        >
          {l.text}
        </text>
      ))}
    </g>
  );
}

/**
 * Invisible full-height hit rects, one per x position, driving hover/click.
 * `slotWidth` may be wider than the visible mark so thin bars stay tappable.
 */
export function HitTargets({
  xs,
  keys,
  slotWidth,
  top,
  height,
  testId,
  onEnter,
  onLeave,
  onClick,
}: {
  xs: number[];
  keys?: (string | number)[];
  slotWidth: number;
  top: number;
  height: number;
  testId?: string;
  onEnter: (index: number) => void;
  onLeave: (index: number) => void;
  onClick: (index: number) => void;
}) {
  return (
    <g>
      {xs.map((x, i) => (
        <rect
          key={`hit-${keys?.[i] ?? i}`}
          data-testid={testId}
          x={x - slotWidth / 2}
          y={top}
          width={slotWidth}
          height={height}
          fill="transparent"
          style={{ cursor: "pointer" }}
          onMouseEnter={() => onEnter(i)}
          onMouseLeave={() => onLeave(i)}
          onClick={() => onClick(i)}
        />
      ))}
    </g>
  );
}

/** Absolutely-positioned tooltip overlay anchored by plot percentages. */
export function ChartTooltip({
  testId,
  leftPct,
  topPct,
  marginTop = -8,
  children,
}: {
  testId: string;
  leftPct: number;
  topPct: number;
  marginTop?: number;
  children: ReactNode;
}) {
  return (
    <div
      data-testid={testId}
      role="tooltip"
      className="pointer-events-none absolute z-10 -translate-x-1/2 -translate-y-full rounded-md border border-border-default bg-bg-card px-3 py-2 text-xs shadow-floating"
      style={{ left: `${leftPct}%`, top: `${topPct}%`, marginTop }}
    >
      {children}
    </div>
  );
}

/**
 * Line mark primitive: a polyline through the given coordinates with optional
 * point markers whose radius/color respond to the active index.
 */
export function LineChart({
  xs,
  ys,
  keys,
  testId,
  className,
  strokeWidth = 1.25,
  showPoints = false,
  activeIdx = null,
  pointClassName,
}: {
  xs: number[];
  ys: number[];
  keys?: (string | number)[];
  testId?: string;
  className: string;
  strokeWidth?: number;
  showPoints?: boolean;
  activeIdx?: number | null;
  pointClassName?: (active: boolean) => string;
}) {
  const d = toLinePath(xs, ys);
  return (
    <>
      {d && (
        <path
          data-testid={testId}
          d={d}
          fill="none"
          stroke="currentColor"
          strokeWidth={strokeWidth}
          className={className}
        />
      )}
      {showPoints &&
        xs.map((x, i) => (
          <circle
            key={keys?.[i] ?? i}
            cx={x}
            cy={ys[i]}
            r={activeIdx === i ? 4 : 2.5}
            className={
              pointClassName
                ? pointClassName(activeIdx === i)
                : activeIdx === i
                  ? "fill-text-primary"
                  : "fill-text-secondary"
            }
          />
        ))}
    </>
  );
}
