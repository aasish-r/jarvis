import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { MoneyFeed } from "../../components/finance/MoneyFeed";
import type { FinanceTransaction } from "../../types/finance";

function refund(
  overrides: Partial<FinanceTransaction> = {},
): FinanceTransaction {
  return {
    id: "t-cb",
    occurred_on: "2026-11-12",
    amount_minor: 25000,
    my_share_minor: 25000,
    currency: "INR",
    direction: "refund",
    one_off: false,
    cashback: true,
    head_id: null,
    head_name: null,
    account_id: "a-card",
    account_name: "HDFC Bank Credit Card",
    merchant: null,
    note: null,
    task_id: null,
    source: "gmail",
    status: "posted",
    title: "Cashback",
    tags: [],
    counterparty: null,
    counter_account_id: null,
    place: null,
    review_question: null,
    review_options: [],
    user_edited: false,
    evidence_count: 1,
    created_at: "2026-11-12T09:00:00Z",
    updated_at: "2026-11-12T09:00:00Z",
    ...overrides,
  };
}

function renderFeed(rows: FinanceTransaction[]) {
  render(
    <MoneyFeed
      rows={rows}
      accounts={[]}
      today="2026-11-12"
      filter="all"
      onFilterChange={vi.fn()}
      needsReviewCount={0}
      headFilter={null}
      tagFilter={null}
      onClearHead={vi.fn()}
      onClearTag={vi.fn()}
      loading={false}
      error={false}
      onRetry={vi.fn()}
      hasMore={false}
      loadingMore={false}
      onLoadMore={vi.fn()}
      onOpen={vi.fn()}
      onReview={vi.fn()}
      busyId={null}
      empty={null}
    />,
  );
}

describe("Feed cashback label", () => {
  afterEach(cleanup);

  it("labels a cashback refund and shows no Head, even a stale one", () => {
    renderFeed([refund({ head_id: "h-1", head_name: "Shopping" })]);
    const row = screen.getByTestId("money-row-t-cb");
    expect(row).toHaveTextContent("Cashback");
    expect(row).not.toHaveTextContent("Shopping");
  });

  it("does not label a plain refund", () => {
    renderFeed([
      refund({
        id: "t-plain",
        cashback: false,
        title: "Amazon refund",
        head_id: "h-1",
        head_name: "Shopping",
      }),
    ]);
    const row = screen.getByTestId("money-row-t-plain");
    expect(row).not.toHaveTextContent("Cashback");
    expect(row).toHaveTextContent("Shopping");
  });
});
