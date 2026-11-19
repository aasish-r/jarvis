import { useState } from "react";
import { Button, Card, EmptyState, SectionLabel, Text } from "../../ui";
import { formatInr, formatMonthLong } from "../../lib/money";
import type { FinanceTrends } from "../../types/finance";
import { MonthlySpendingChart } from "../charts/MonthlySpendingChart";
import { SpendingByHeadList } from "../charts/SpendingByHeadList";
import {
  currentMonthSpend,
  hasSpending,
  monthSpend,
  type TrendMode,
} from "../charts/spendingTrends";
import { TrendModeToggle } from "./TrendModeToggle";

interface Props {
  trends?: FinanceTrends;
  loading?: boolean;
  error?: boolean;
  onRetry?(): void;
  testId?: string;
  /** `YYYY-MM` the page is on: highlighted in the chart and read in the headline. */
  selectedMonth?: string;
  /** A tap on a bar. Without it the bars are not interactive (the Pane). */
  onSelectMonth?(month: string): void;
  /** How many months the chart spans; the 6/12 switch shows with `onMonthsChange`. */
  months?: ChartMonths;
  onMonthsChange?(months: ChartMonths): void;
  /** The by-Head list; the Money page leaves it to Where it went. */
  showHeads?: boolean;
  /** The filter the chart was asked for in chat ("Dining · last 12 months"). */
  filterLabel?: string;
}

export type ChartMonths = 6 | 12;
const CHART_MONTHS: readonly ChartMonths[] = [6, 12];

const MODE_CAPTION: Record<TrendMode, string> = {
  all: "this month, my share",
  everyday: "this month, everyday only",
  recurring: "this month, recurring only",
  oneoff: "this month, one-off only",
};

const MODE_SUFFIX: Record<TrendMode, string> = {
  all: "my share",
  everyday: "everyday only",
  recurring: "recurring only",
  oneoff: "one-off only",
};

/**
 * Monthly spending with the One-off split and the by-Head breakdown. One
 * renderer for the Money workspace card and the `finance.trends` Pane, so the
 * page and the Conversation cannot disagree about the shape of the month.
 */
export function SpendingTrendsCard({
  trends,
  loading = false,
  error = false,
  onRetry,
  testId = "finance-trends",
  selectedMonth,
  onSelectMonth,
  months = 6,
  onMonthsChange,
  showHeads = true,
  filterLabel,
}: Props) {
  const [mode, setMode] = useState<TrendMode>("all");

  if (loading) {
    return (
      <Card data-testid={testId} padding="md">
        <SectionLabel>Spending</SectionLabel>
        <Text variant="dim" className="mt-3">
          Loading trends…
        </Text>
      </Card>
    );
  }

  if (error || !trends) {
    return (
      <Card data-testid={testId} padding="md">
        <SectionLabel>Spending</SectionLabel>
        <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
          <Text variant="muted">Trends didn&apos;t load.</Text>
          {onRetry ? (
            <Button variant="ghost" size="sm" onClick={onRetry}>
              Try again
            </Button>
          ) : null}
        </div>
      </Card>
    );
  }

  const selected = selectedMonth
    ? trends.total.find((month) => month.month === selectedMonth)
    : undefined;
  const headlineValue = selected
    ? monthSpend(selected, mode)
    : currentMonthSpend(
        trends.current_month_total_minor,
        trends.current_month_one_off_minor,
        trends.current_month_recurring_minor ?? 0,
        mode,
      );
  // A stepper month older than the window falls back to this month, labelled
  // as such, rather than naming a month the figure does not belong to.
  const caption = selected
    ? `${formatMonthLong(selected.month)}, ${MODE_SUFFIX[mode]}`
    : MODE_CAPTION[mode];

  // The estimate for the same month as the headline: pale, labelled, never in it.
  const probably =
    mode === "all"
      ? selected
        ? (selected.probably_spending_minor ?? 0)
        : (trends.current_month_probably_spending_minor ?? 0)
      : 0;

  return (
    <Card data-testid={testId} padding="md">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <SectionLabel>Spending</SectionLabel>
          <div className="mt-1 font-serif text-hero tracking-heading tabular-nums">
            {formatInr(headlineValue)}
          </div>
          <Text variant="dim">
            {filterLabel ? `${filterLabel} · ${caption}` : caption}
          </Text>
          {probably > 0 ? (
            <Text variant="dim" className="tabular-nums">
              probably {formatInr(probably)} more, still waiting
            </Text>
          ) : null}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <TrendModeToggle mode={mode} onChange={setMode} />
          {onMonthsChange ? (
            <div className="flex gap-1" role="group" aria-label="Months shown">
              {CHART_MONTHS.map((option) => (
                <Button
                  key={option}
                  size="sm"
                  variant={months === option ? "primary" : "ghost"}
                  aria-pressed={months === option}
                  onClick={() => onMonthsChange(option)}
                >
                  {option}M
                </Button>
              ))}
            </div>
          ) : null}
        </div>
      </div>

      {!hasSpending(trends) ? (
        <EmptyState className="mt-4">No spending recorded yet.</EmptyState>
      ) : (
        <>
          <MonthlySpendingChart
            months={trends.total}
            mode={mode}
            selectedMonth={selectedMonth}
            onSelectMonth={onSelectMonth}
          />
          {showHeads ? (
            <SpendingByHeadList heads={trends.by_head} mode={mode} />
          ) : null}
        </>
      )}
    </Card>
  );
}
