import { SpendingTrendsCard } from "../components/finance/SpendingTrendsCard";
import { EmptyState } from "../ui";
import type {
  FinanceTrendHead,
  FinanceTrendMonth,
  FinanceTrends,
} from "../types/finance";
import type { ViewComponentProps } from "./registry";

/**
 * The wire payload of the backend `finance.trends` spec: the same shapes as the
 * REST trends read. Fields stay optional here because a persisted View
 * Reference may predate a field; the adapter normalises them for the renderer.
 */
export interface FinanceTrendsPayload extends Record<string, unknown> {
  total?: FinanceTrendMonth[];
  by_head?: FinanceTrendHead[];
  current_month_total_minor?: number;
  current_month_one_off_minor?: number;
  current_month_recurring_minor?: number;
  current_month_probably_spending_minor?: number;
  current_month_probably_spending_count?: number;
  /** What the Assistant filtered the chart by, e.g. "Dining · last 12 months". */
  filter_label?: string | null;
}

/**
 * The Assistant's `finance.trends` Pane: the same spending-trends renderer the
 * Money workspace uses, so the Conversation and the page cannot disagree.
 */
export function FinanceTrendsView({
  payload,
}: ViewComponentProps<FinanceTrendsPayload>) {
  if (!Array.isArray(payload.total) || !Array.isArray(payload.by_head)) {
    return <EmptyState>Spending trends aren&apos;t ready yet.</EmptyState>;
  }

  const trends: FinanceTrends = {
    total: payload.total.map((month) => ({
      month: month.month,
      total_minor: month.total_minor,
      one_off_minor: month.one_off_minor ?? 0,
      recurring_minor: month.recurring_minor ?? 0,
      probably_spending_minor: month.probably_spending_minor ?? 0,
      probably_spending_count: month.probably_spending_count ?? 0,
    })),
    by_head: payload.by_head.map((head) => ({
      head_id: head.head_id ?? null,
      name: head.name,
      total_minor: head.total_minor,
      one_off_minor: head.one_off_minor ?? 0,
      recurring_minor: head.recurring_minor ?? 0,
    })),
    current_month_total_minor: payload.current_month_total_minor ?? 0,
    current_month_one_off_minor: payload.current_month_one_off_minor ?? 0,
    current_month_recurring_minor: payload.current_month_recurring_minor ?? 0,
    current_month_probably_spending_minor:
      payload.current_month_probably_spending_minor ?? 0,
    current_month_probably_spending_count:
      payload.current_month_probably_spending_count ?? 0,
  };

  return (
    <section data-testid="finance-trends-view">
      <SpendingTrendsCard
        trends={trends}
        testId="finance-trends-card"
        filterLabel={payload.filter_label ?? undefined}
      />
    </section>
  );
}
