import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { MoneyFeed } from "../../components/finance/MoneyFeed";
import type { FinanceTransaction } from "../../types/finance";

function expense(
  overrides: Partial<FinanceTransaction> = {},
): FinanceTransaction {
  return {
    id: "t-share",
    occurred_on: "2026-11-12",
    amount_minor: 25000,
    my_share_minor: 25000,
    currency: "INR",
    direction: "expense",
    one_off: false,
    cashback: false,
    head_id: null,
    head_name: null,
    account_id: "a-card",
    account_name: "HDFC Bank Credit Card",
    merchant: null,
    note: null,
    task_id: null,
    source: "gmail",
    status: "posted",
    title: "Tickets",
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

describe("Money row My share", () => {
  afterEach(cleanup);

  it("S4: ₹0 share shows the unsigned muted total and 'Not yours · Comment'", () => {
    renderFeed([expense({ my_share_minor: 0, note: "for dad" })]);
    const li = screen.getByTestId("money-row-t-share");
    const amount = within(li).getByText("₹250");
    expect(amount.className).toContain("text-text-muted");
    expect(li.textContent).not.toContain("−");
    expect(within(li).getByText("Not yours · for dad")).toBeTruthy();
  });

  it("S5: a partial share shows −My share and 'of ₹total · Comment'", () => {
    renderFeed([expense({ my_share_minor: 10000, note: "with Ravi" })]);
    const li = screen.getByTestId("money-row-t-share");
    expect(within(li).getByText("−₹100")).toBeTruthy();
    expect(within(li).getByText("of ₹250 · with Ravi")).toBeTruthy();
  });

  it("S6: a full share is unchanged and hides the Comment", () => {
    renderFeed([expense({ note: "lunch" })]);
    const li = screen.getByTestId("money-row-t-share");
    expect(within(li).getByText("−₹250")).toBeTruthy();
    expect(li.textContent).not.toContain("lunch");
    expect(li.textContent).not.toContain("Not yours");
  });

  it("truncates a long Comment on one line", () => {
    renderFeed([expense({ my_share_minor: 0, note: "x ".repeat(80) })]);
    const line = screen.getByText(/^Not yours · x/);
    expect(line.className).toContain("truncate");
  });
});
