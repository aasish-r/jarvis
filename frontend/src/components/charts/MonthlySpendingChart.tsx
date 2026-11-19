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
  everydaySpend,
  monthSpend,
  TREND_MODE_LABELS,
  type TrendMode,
} from "./spendingTrends";
import { tickValuesAround } from "./timeSeries";

/** The fill of each isolated series; the same colours as its slice of All. */
const MODE_FILL: Record<TrendMode, string> = {
  all: "fill-accent-gold-soft",
  everyday: "fill-accent-gold-soft",
  recurring: "fill-text-secondary",
  oneoff: "fill-accent-gold-dark",
};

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
 * The monthly spending series: Recurring, Everyday and One-off stacked when All
 * is active, each isolated by its own filter. In All the month's Probably
 * spending estimate (#526) sits on top as a pale "probably" ghost, outside the
 * total and the value label. The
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
  const ghostOf = (month: FinanceTrendMonth) =>
    mode === "all" && month.total_minor >= 0
      ? Math.max(0, month.probably_spending_minor ?? 0)
      : 0;
  const minValue = Math.min(0, ...values);
  const maxValue = Math.max(
    1,
    ...months.map((month, index) => values[index] + ghostOf(month)),
  );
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
          const everyday = everydaySpend(month);
          const recurring = month.recurring_minor ?? 0;
          const oneOff = month.one_off_minor;
          const ghost = ghostOf(month);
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
            // Segments stack from the baseline: Recurring, Everyday, One-off,
            // then the ghost. A refund-heavy part (negative) draws nothing.
            const segments = [
              {
                key: "recurring",
                value: recurring,
                className: "fill-text-secondary",
              },
              {
                key: "everyday",
                value: everyday,
                className: "fill-accent-gold-soft",
              },
              {
                key: "one-off",
                value: oneOff,
                className: "fill-accent-gold-dark",
              },
            ];
            let top = zeroY;
            const bars = segments.map((segment) => {
              const height = segment.value > 0 ? heightFor(segment.value) : 0;
              top -= height;
              return (
                <rect
                  key={segment.key}
                  data-testid={`${testId}-${segment.key}`}
                  x={x}
                  y={top}
                  width={barWidth}
                  height={height}
                  rx={2}
                  className={segment.className}
                >
                  <title>{title}</title>
                </rect>
              );
            });
            const ghostHeight = ghost > 0 ? heightFor(ghost) : 0;
            return (
              <g key={month.month}>
                {bars}
                {ghostHeight > 0 ? (
                  <rect
                    data-testid={`${testId}-probably`}
                    x={x}
                    y={top - ghostHeight}
                    width={barWidth}
                    height={ghostHeight}
                    rx={2}
                    strokeDasharray="3 2"
                    className="fill-accent-gold-pale stroke-accent-gold"
                  >
                    <title>{`${title} · probably ${formatInr(ghost)} more, still waiting`}</title>
                  </rect>
                ) : null}
                <text
                  x={center}
                  y={top - ghostHeight - 6}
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
                className={negative ? "fill-text-dim" : MODE_FILL[mode]}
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
          {mode === "all" ? (
            <>
              {(activeMonth.recurring_minor ?? 0) !== 0 ? (
                <div className="tabular-nums text-text-dim">
                  {formatInr(activeMonth.recurring_minor ?? 0)} recurring
                </div>
              ) : null}
              {everydaySpend(activeMonth) !== 0 ? (
                <div className="tabular-nums text-text-dim">
                  {formatInr(everydaySpend(activeMonth))} everyday
                </div>
              ) : null}
              {activeMonth.one_off_minor !== 0 ? (
                <div className="tabular-nums text-text-dim">
                  {formatInr(activeMonth.one_off_minor)} one-off
                </div>
              ) : null}
              {(activeMonth.probably_spending_minor ?? 0) > 0 ? (
                <div className="tabular-nums text-text-dim">
                  probably {formatInr(activeMonth.probably_spending_minor ?? 0)}{" "}
                  more
                </div>
              ) : null}
            </>
          ) : null}
        </ChartTooltip>
      ) : null}

      {mode === "all" ? (
        <div className="mt-1 flex flex-wrap items-center gap-4">
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-block h-2 w-2 rounded-sm bg-text-secondary" />
            <Text variant="dim">Recurring</Text>
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-block h-2 w-2 rounded-sm bg-accent-gold-soft" />
            <Text variant="dim">Everyday</Text>
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-block h-2 w-2 rounded-sm bg-accent-gold-dark" />
            <Text variant="dim">One-off</Text>
          </span>
          {months.some((month) => ghostOf(month) > 0) ? (
            <span className="inline-flex items-center gap-1.5">
              <span className="inline-block h-2 w-2 rounded-sm border border-dashed border-accent-gold bg-accent-gold-pale" />
              <Text variant="dim">probably</Text>
            </span>
          ) : null}
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-block h-2 w-2 rounded-sm bg-text-dim" />
            <Text variant="dim">Net refund</Text>
          </span>
        </div>
      ) : null}
    </div>
  );
}
