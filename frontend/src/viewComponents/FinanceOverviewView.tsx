import { AvailableCard } from "../components/finance/AvailableCard";
import { EmptyState } from "../ui";
import type { FinanceOverview } from "../types/finance";
import type { ViewComponentProps } from "./registry";

/**
 * The Assistant's `finance.overview` Pane: the same itemised Available card the
 * Money workspace renders, so the Conversation and the page cannot disagree.
 */
export interface FinanceOverviewPayload
  extends Record<string, unknown>, FinanceOverview {}

export function FinanceOverviewView({
  payload,
}: ViewComponentProps<FinanceOverviewPayload>) {
  if (!payload.window || !payload.components || !payload.accounts) {
    return <EmptyState>Available isn't ready yet.</EmptyState>;
  }
  return (
    <section data-testid="finance-overview-view">
      <AvailableCard overview={payload} testId="finance-overview-card" />
    </section>
  );
}
