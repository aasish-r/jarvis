import { EmptyState, ProgressBar, SectionLabel, Text } from "../../ui";
import { formatInr } from "../../lib/money";
import type { FinanceTrendHead } from "../../types/finance";
import {
  byHeadRows,
  emptyHeadText,
  headRowsTotal,
  type TrendMode,
} from "./spendingTrends";

interface Props {
  heads: FinanceTrendHead[];
  mode: TrendMode;
  title?: string;
  testId?: string;
}

/**
 * Spending by Head for the current month, filtered exactly like the monthly
 * series. One renderer for the Money page and the Assistant Pane (#328).
 */
export function SpendingByHeadList({
  heads,
  mode,
  title = "By Head · this month",
  testId = "finance-by-head",
}: Props) {
  const rows = byHeadRows(heads, mode);
  const maxValue = Math.max(1, ...rows.map((row) => Math.abs(row.value_minor)));

  return (
    <section
      data-testid={testId}
      className="mt-4 border-t border-border-subtle pt-3"
    >
      <div className="flex items-baseline justify-between gap-3">
        <SectionLabel>{title}</SectionLabel>
        <Text variant="dim" className="tabular-nums">
          {formatInr(headRowsTotal(rows))} total
        </Text>
      </div>

      {rows.length === 0 ? (
        <EmptyState className="mt-2">{emptyHeadText(mode)}</EmptyState>
      ) : (
        <ul className="mt-2 space-y-2.5">
          {rows.map((row) => (
            <li
              key={row.head_id ?? "unsorted"}
              data-testid={
                row.head_id === null ? "finance-head-unsorted" : undefined
              }
            >
              <div className="flex items-baseline justify-between gap-3">
                <Text variant={row.head_id === null ? "dim" : "body"}>
                  {row.name}
                </Text>
                <Text variant="body" className="tabular-nums">
                  {formatInr(row.value_minor)}
                </Text>
              </div>
              <ProgressBar
                value={(Math.abs(row.value_minor) / maxValue) * 100}
                label={`${row.name} share`}
                className="mt-1"
              />
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
