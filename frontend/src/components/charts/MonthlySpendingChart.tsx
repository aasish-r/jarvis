import { Text } from "../../ui";
import { formatInr, formatMonthLabel } from "../../lib/money";
import type { FinanceTrendMonth } from "../../types/finance";
import {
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
}

/**
 * The monthly spending series, with the One-off part stacked on the regular
 * baseline when All is active and filtered away for Regular / One-off. One
 * renderer for the Money page and the Assistant Pane (#328).
 */
export function MonthlySpendingChart({
  months,
  mode,
  testId = "finance-month-chart",
  ariaLabel,
}: Props) {
  if (months.length === 0) return null;

  const values = months.map((month) => monthSpend(month, mode));
  const maxValue = Math.max(1, ...values);
  // Snap the domain outward so the tallest bar and its label fit above the
  // top gridline instead of clipping at the plot edge.
  const { ticks, hi } = tickValuesAround(0, maxValue, 3);

  const plotBottom = H - PB;
  const plotH = plotBottom - PT;
  const plotW = W - PL - PR;
  const yFor = (value: number) => plotBottom - (value / hi) * plotH;

  const slot = plotW / months.length;
  const barWidth = Math.min(42, slot * 0.52);
  const baseline = yFor(0);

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

  return (
    <div className="mt-4" data-testid={testId}>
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
          const regular = month.total_minor - month.one_off_minor;
          const oneOff = month.one_off_minor;
          const regularHeight = Math.max(0, (regular / hi) * plotH);
          const oneOffHeight = Math.max(0, (oneOff / hi) * plotH);
          const value = monthSpend(month, mode);
          const title = `${formatMonthLabel(month.month)}: ${formatInr(value)}`;
          const isCurrent = index === months.length - 1;
          const top =
            mode === "oneoff"
              ? baseline - oneOffHeight
              : mode === "regular"
                ? baseline - regularHeight
                : baseline - regularHeight - oneOffHeight;

          return (
            <g key={month.month}>
              {mode === "all" ? (
                <>
                  <rect
                    data-testid={`${testId}-regular`}
                    x={x}
                    y={baseline - regularHeight}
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
                    y={baseline - regularHeight - oneOffHeight}
                    width={barWidth}
                    height={oneOffHeight}
                    rx={2}
                    className="fill-accent-gold"
                  >
                    <title>{title}</title>
                  </rect>
                </>
              ) : (
                <rect
                  data-testid={`${testId}-${mode}`}
                  x={x}
                  y={top}
                  width={barWidth}
                  height={mode === "regular" ? regularHeight : oneOffHeight}
                  rx={2}
                  className={
                    mode === "regular"
                      ? "fill-text-secondary"
                      : "fill-accent-gold"
                  }
                >
                  <title>{title}</title>
                </rect>
              )}
              {value > 0 ? (
                <text
                  x={center}
                  y={top - 6}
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
      </svg>

      {mode === "all" ? (
        <div className="mt-1 flex items-center gap-4">
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-block h-2 w-2 rounded-sm bg-text-secondary" />
            <Text variant="dim">Regular</Text>
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-block h-2 w-2 rounded-sm bg-accent-gold" />
            <Text variant="dim">One-off</Text>
          </span>
        </div>
      ) : null}
    </div>
  );
}
