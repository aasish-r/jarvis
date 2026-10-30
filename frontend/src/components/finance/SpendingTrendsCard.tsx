import { useState } from "react";
import {
  Button,
  Card,
  EmptyState,
  ProgressBar,
  SectionLabel,
  Text,
} from "../../ui";
import { formatInr, formatMonthLabel } from "../../lib/money";
import type { FinanceTrends } from "../../types/finance";

type TrendMode = "all" | "regular" | "oneoff";

interface Props {
  trends: FinanceTrends;
  loading?: boolean;
}

const MODE_LABELS: Record<TrendMode, string> = {
  all: "All",
  regular: "Regular",
  oneoff: "One-off",
};

/** Monthly spending with the one-off split, plus the by-Head breakdown. */
export function SpendingTrendsCard({ trends, loading }: Props) {
  const [mode, setMode] = useState<TrendMode>("all");

  const points = trends.total.map((month) => ({
    month: month.month,
    value:
      mode === "all"
        ? month.total_minor
        : mode === "regular"
          ? month.total_minor - month.one_off_minor
          : month.one_off_minor,
  }));
  const currentMonthValue =
    mode === "all"
      ? trends.current_month_total_minor
      : mode === "regular"
        ? trends.current_month_total_minor - trends.current_month_one_off_minor
        : trends.current_month_one_off_minor;
  const maxByHead = Math.max(
    1,
    ...trends.by_head.map((head) => Math.abs(head.total_minor)),
  );

  if (loading) {
    return (
      <Card data-testid="finance-trends" padding="md">
        <SectionLabel>Spending</SectionLabel>
        <Text variant="dim" className="mt-3">
          Loading trends…
        </Text>
      </Card>
    );
  }

  return (
    <Card data-testid="finance-trends" padding="md">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <SectionLabel>Spending</SectionLabel>
          <div className="mt-1 font-serif text-hero tracking-heading tabular-nums">
            {formatInr(currentMonthValue)}
          </div>
          <Text variant="dim">this month, your share</Text>
        </div>
        <div className="flex gap-1">
          {(Object.keys(MODE_LABELS) as TrendMode[]).map((option) => (
            <Button
              key={option}
              size="sm"
              variant={mode === option ? "primary" : "ghost"}
              aria-pressed={mode === option}
              onClick={() => setMode(option)}
            >
              {MODE_LABELS[option]}
            </Button>
          ))}
        </div>
      </div>

      {points.length === 0 ? (
        <EmptyState className="mt-4">No spending recorded yet.</EmptyState>
      ) : (
        <svg
          viewBox="0 0 320 130"
          role="img"
          aria-label={`Monthly spending, ${MODE_LABELS[mode].toLowerCase()}`}
          className="mt-4 w-full"
          data-testid="finance-trend-chart"
        >
          {points.map((point, index) => {
            const slot = 300 / points.length;
            const barWidth = Math.min(34, slot * 0.55);
            const x = 10 + index * slot + (slot - barWidth) / 2;
            const max = Math.max(1, ...points.map((p) => p.value));
            const height = Math.max(2, (Math.abs(point.value) / max) * 88);
            const isCurrent = index === points.length - 1;
            return (
              <g key={point.month}>
                <rect
                  x={x}
                  y={108 - height}
                  width={barWidth}
                  height={height}
                  rx={2}
                  className={
                    isCurrent ? "fill-accent-gold" : "fill-accent-gold-soft"
                  }
                >
                  <title>
                    {`${formatMonthLabel(point.month)}: ${formatInr(point.value)}`}
                  </title>
                </rect>
                <text
                  x={x + barWidth / 2}
                  y={122}
                  textAnchor="middle"
                  className={
                    isCurrent
                      ? "fill-text-secondary text-tiny"
                      : "fill-text-dim text-tiny"
                  }
                >
                  {formatMonthLabel(point.month)}
                </text>
              </g>
            );
          })}
        </svg>
      )}

      <div className="mt-4">
        <div className="flex items-baseline justify-between gap-3">
          <SectionLabel>By Head · this month</SectionLabel>
          <Text variant="dim">
            {formatInr(trends.current_month_total_minor)} total
          </Text>
        </div>
        {trends.by_head.length === 0 ? (
          <EmptyState className="mt-2">Nothing sorted this month.</EmptyState>
        ) : (
          <ul className="mt-2 space-y-2.5">
            {trends.by_head.map((head) => (
              <li key={head.head_id ?? "unsorted"}>
                <div className="flex items-baseline justify-between gap-3">
                  <Text variant="body">{head.name}</Text>
                  <Text variant="body" className="tabular-nums">
                    {formatInr(head.total_minor)}
                  </Text>
                </div>
                <ProgressBar
                  value={(Math.abs(head.total_minor) / maxByHead) * 100}
                  label={`${head.name} share`}
                  className="mt-1"
                />
              </li>
            ))}
          </ul>
        )}
      </div>
    </Card>
  );
}
