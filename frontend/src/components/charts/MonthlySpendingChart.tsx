import { useState } from "react";
import { Text } from "../../ui";
import { formatInr, formatMonthLabel } from "../../lib/money";
import type { FinanceTrendMonth } from "../../types/finance";
import {
  ChartTooltip,
  HitTargets,
  XAxisLabels,
  YAxisGrid,
  type AxisTick,
  type XAxisLabel,
} from "./Chart";
import {
  compactInr,
  monthSpend,
  TREND_MODE_LABELS,
  type TrendMode,
} from "./spendingTrends";
import { tickValuesAround } from "./timeSeries";

const W = 640;
const H = 224;
const PT = 22;
const PB = 30;
const PL = 48;
const PR = 8;

interface Props {
  months: FinanceTrendMonth[];
  mode: TrendMode;
  testId?: string;
  ariaLabel?: string;
  /** `YYYY-MM` to emphasise; the newest month is emphasised when absent. */
  selectedMonth?: string;
  /** A tap on a month's slot. Without it a click does nothing (the Pane). */
  onSelectMonth?(month: string): void;
}

/**
 * The monthly spending series, with the One-off part stacked on the regular
 * baseline when All is active and filtered away for Regular / One-off. The
 * value label is always shown, including a net-negative (refund-heavy) month,
 * which renders below the zero line rather than being clamped to zero. One
 * renderer for the Money page and the Assistant Pane (#328).
 */
export function MonthlySpendingChart({
  months,
  mode,
  testId = "finance-month-chart",
  ariaLabel,
  selectedMonth,
  onSelectMonth,
}: Props) {
  const [activeIdx, setActiveIdx] = useState<number | null>(null);
  if (months.length === 0) return null;

  const values = months.map((month) => monthSpend(month, mode));
  const minValue = Math.min(0, ...values);
  const maxValue = Math.max(1, ...values);
  // Snap the domain outward so the tallest bar and its label fit inside the
  // plot; a negative domain leaves room below the zero line for refund months.
  const { ticks, lo, hi } = tickValuesAround(minValue, maxValue, 4);

  const plotBottom = H - PB;
  const plotH = plotBottom - PT;
  const plotW = W - PL - PR;
  const valueRange = hi - lo || 1;
  const yFor = (value: number) =>
    plotBottom - ((value - lo) / valueRange) * plotH;
  const heightFor = (value: number) => (Math.abs(value) / valueRange) * plotH;
  const zeroY = yFor(0);

  const slot = plotW / months.length;
  const barWidth = Math.min(42, slot * 0.52);

  const yTicks: AxisTick[] = ticks.map((tick) => ({
    key: `tick-${tick}`,
    value: tick,
    y: yFor(tick),
    label: compactInr(tick),
  }));
  const xLabels: XAxisLabel[] = months.map((month, index) => ({
    key: month.month,
    x: PL + slot * (index + 0.5),
    text: formatMonthLabel(month.month),
  }));

  const activeMonth = activeIdx === null ? undefined : months[activeIdx];
  const activeValue = activeMonth ? monthSpend(activeMonth, mode) : 0;
  const activeTopY = yFor(Math.max(activeValue, 0));

  return (
    <div className="relative mt-4" data-testid={testId}>
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="h-auto w-full"
        role="img"
        aria-label={
          ariaLabel ??
          `Monthly spending, ${TREND_MODE_LABELS[mode].toLowerCase()}`
        }
      >
        <YAxisGrid
          testId={`${testId}-y-axis`}
          ticks={yTicks}
          left={PL}
          right={W - PR}
        />

        {months.map((month, index) => {
          const center = PL + slot * (index + 0.5);
          const x = center - barWidth / 2;
          const value = monthSpend(month, mode);
          const negative = value < 0;
          const regular = month.total_minor - month.one_off_minor;
          const oneOff = month.one_off_minor;
          const title = `${formatMonthLabel(month.month)}: ${formatInr(value)}`;
          const isCurrent = selectedMonth
            ? month.month === selectedMonth
            : index === months.length - 1;
          const labelY = negative
            ? zeroY + heightFor(value) + 12
            : zeroY - heightFor(value) - 6;

          if (mode === "all") {
            if (month.total_minor < 0) {
              // Refunds outweighed spending: one honest net-refund bar below
              // the baseline, not a silently clamped zero.
              const height = heightFor(month.total_minor);
              return (
                <g key={month.month}>
                  <rect
                    data-testid={`${testId}-negative`}
                    x={x}
                    y={zeroY}
                    width={barWidth}
                    height={height}
                    rx={2}
                    className="fill-text-dim"
                  >
                    <title>{title}</title>
                  </rect>
                  <text
                    x={center}
                    y={labelY}
                    textAnchor="middle"
                    className="fill-text-dim text-tiny"
                  >
                    {formatInr(value)}
                  </text>
                </g>
              );
            }
            const regularHeight = regular > 0 ? heightFor(regular) : 0;
            const oneOffHeight = oneOff > 0 ? heightFor(oneOff) : 0;
            return (
              <g key={month.month}>
                <rect
                  data-testid={`${testId}-regular`}
                  x={x}
                  y={zeroY - regularHeight}
                  width={barWidth}
                  height={regularHeight}
                  rx={2}
                  className="fill-text-secondary"
                >
                  <title>{title}</title>
                </rect>
                <rect
                  data-testid={`${testId}-one-off`}
                  x={x}
                  y={zeroY - regularHeight - oneOffHeight}
                  width={barWidth}
                  height={oneOffHeight}
                  rx={2}
                  className="fill-accent-gold"
                >
                  <title>{title}</title>
                </rect>
                <text
                  x={center}
                  y={zeroY - regularHeight - oneOffHeight - 6}
                  textAnchor="middle"
                  className={
                    isCurrent
                      ? "fill-text-primary text-tiny"
                      : "fill-text-dim text-tiny"
                  }
                >
                  {formatInr(value)}
                </text>
              </g>
            );
          }

          const height = heightFor(value);
          return (
            <g key={month.month}>
              <rect
                data-testid={`${testId}-${mode}`}
                x={x}
                y={negative ? zeroY : zeroY - height}
                width={barWidth}
                height={height}
                rx={2}
                className={
                  negative
                    ? "fill-text-dim"
                    : mode === "regular"
                      ? "fill-text-secondary"
                      : "fill-accent-gold"
                }
              >
                <title>{title}</title>
              </rect>
              {value !== 0 ? (
                <text
                  x={center}
                  y={labelY}
                  textAnchor="middle"
                  className={
                    isCurrent
                      ? "fill-text-primary text-tiny"
                      : "fill-text-dim text-tiny"
                  }
                >
                  {formatInr(value)}
                </text>
              ) : null}
            </g>
          );
        })}

        <XAxisLabels
          testId={`${testId}-x-axis`}
          labels={xLabels}
          y={H - PB + 16}
        />

        <HitTargets
          xs={xLabels.map((label) => label.x)}
          keys={months.map((month) => month.month)}
          slotWidth={slot}
          top={0}
          height={H}
          testId={`${testId}-hit`}
          onEnter={setActiveIdx}
          onLeave={() => setActiveIdx(null)}
          onClick={(index) => onSelectMonth?.(months[index].month)}
        />
      </svg>

      {activeMonth ? (
        <ChartTooltip
          testId={`${testId}-tooltip`}
          leftPct={((PL + slot * ((activeIdx ?? 0) + 0.5)) / W) * 100}
          topPct={(activeTopY / H) * 100}
        >
          <div className="text-text-dim">
            {formatMonthLabel(activeMonth.month)}
          </div>
          <div className="tabular-nums text-text-primary">
            {formatInr(activeValue)}
          </div>
          {mode === "all" && activeMonth.one_off_minor !== 0 ? (
            <div className="tabular-nums text-text-dim">
              {formatInr(activeMonth.one_off_minor)} one-off
            </div>
          ) : null}
        </ChartTooltip>
      ) : null}

      {mode === "all" ? (
        <div className="mt-1 flex flex-wrap items-center gap-4">
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-block h-2 w-2 rounded-sm bg-text-secondary" />
            <Text variant="dim">Regular</Text>
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-block h-2 w-2 rounded-sm bg-accent-gold" />
            <Text variant="dim">One-off</Text>
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-block h-2 w-2 rounded-sm bg-text-dim" />
            <Text variant="dim">Net refund</Text>
          </span>
        </div>
      ) : null}
    </div>
  );
}
