import { useState } from "react";
import { Button, Card, EmptyState, SectionLabel, Text } from "../../ui";
import { formatInr } from "../../lib/money";
import type { FinanceTrends } from "../../types/finance";
import { MonthlySpendingChart } from "../charts/MonthlySpendingChart";
import { SpendingByHeadList } from "../charts/SpendingByHeadList";
import {
  currentMonthSpend,
  hasSpending,
  type TrendMode,
} from "../charts/spendingTrends";
import { TrendModeToggle } from "./TrendModeToggle";

interface Props {
  trends?: FinanceTrends;
  loading?: boolean;
  error?: boolean;
  onRetry?(): void;
  testId?: string;
}

const MODE_CAPTION: Record<TrendMode, string> = {
  all: "this month, my share",
  regular: "this month, regular only",
  oneoff: "this month, one-off only",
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

  const currentValue = currentMonthSpend(
    trends.current_month_total_minor,
    trends.current_month_one_off_minor,
    mode,
  );

  return (
    <Card data-testid={testId} padding="md">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <SectionLabel>Spending</SectionLabel>
          <div className="mt-1 font-serif text-hero tracking-heading tabular-nums">
            {formatInr(currentValue)}
          </div>
          <Text variant="dim">{MODE_CAPTION[mode]}</Text>
        </div>
        <TrendModeToggle mode={mode} onChange={setMode} />
      </div>

      {!hasSpending(trends) ? (
        <EmptyState className="mt-4">No spending recorded yet.</EmptyState>
      ) : (
        <>
          <MonthlySpendingChart months={trends.total} mode={mode} />
          <SpendingByHeadList heads={trends.by_head} mode={mode} />
        </>
      )}
    </Card>
  );
}
