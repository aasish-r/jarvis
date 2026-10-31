import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ReviewStrip } from "../../components/finance/ReviewStrip";
import type {
  FinanceHead,
  FinanceReviewCandidate,
  FinanceTransaction,
} from "../../types/finance";

const HEADS: FinanceHead[] = [
  {
    id: "h-fuel",
    name: "Fuel",
    sort_order: 0,
    is_archived: false,
    created_at: "2026-10-01T00:00:00Z",
    updated_at: "2026-10-01T00:00:00Z",
  },
  {
    id: "h-car",
    name: "Car service",
    sort_order: 1,
    is_archived: false,
    created_at: "2026-10-01T00:00:00Z",
    updated_at: "2026-10-01T00:00:00Z",
  },
];

const CANDIDATE: FinanceReviewCandidate = {
  id: "c1",
  source: "phone",
  status: "staged",
  kind: "expense",
  amount_minor: 600_000,
  direction: "expense",
  merchant: "CAR SERVICE",
  occurred_on: "2026-10-26",
  account_last4: "2210",
  reference_id: null,
  parser_version: "hdfc-card-v1",
  suggested_head_id: "h-car",
  suggested_head_name: "Car service",
  sender: "alerts@hdfcbank.com",
  subject: "HDFC Bank: Rs 6,000.00 spent on your Infinia card",
  received_at: "2026-10-26T19:42:00Z",
  note: null,
  created_at: "2026-10-26T19:42:00Z",
};

const UNSORTED: FinanceTransaction = {
  id: "t-unsorted",
  occurred_on: "2026-10-30",
  amount_minor: 64_000,
  my_share_minor: 64_000,
  currency: "INR",
  direction: "expense",
  one_off: false,
  head_id: null,
  head_name: null,
  account_id: null,
  account_name: null,
  merchant: "Swiggy",
  note: null,
  task_id: null,
  source: "phone",
  status: "needs_review",
  created_at: "2026-10-30T09:00:00Z",
  updated_at: "2026-10-30T09:00:00Z",
};

const SORTED: FinanceTransaction = {
  ...UNSORTED,
  id: "t-sorted",
  merchant: "CAR SERVICE",
  amount_minor: 300000,
  my_share_minor: 300000,
  head_id: "h-car",
  head_name: "Car service",
};

function renderStrip(overrides: {
  onAssign?: (transaction: FinanceTransaction, headId: string) => void;
  candidates?: FinanceReviewCandidate[];
  transactions?: FinanceTransaction[];
  onAcceptCandidate?: (
    candidate: FinanceReviewCandidate,
    headId: string | null,
  ) => void;
  onIgnoreCandidate?: (candidate: FinanceReviewCandidate) => void;
}) {
  return render(
    <ReviewStrip
      transactions={overrides.transactions ?? []}
      candidates={overrides.candidates ?? []}
      heads={HEADS}
      onAssign={overrides.onAssign ?? vi.fn()}
      onAcceptCandidate={overrides.onAcceptCandidate ?? vi.fn()}
      onIgnoreCandidate={overrides.onIgnoreCandidate ?? vi.fn()}
    />,
  );
}

describe("ReviewStrip capture candidates", () => {
  it("shows the evidence header, source chip and suggested Head", () => {
    renderStrip({ candidates: [CANDIDATE] });

    const row = screen.getByTestId("finance-review-candidate-c1");
    expect(within(row).getByText("CAR SERVICE")).toBeInTheDocument();
    expect(within(row).getByText("₹6,000")).toBeInTheDocument();
    expect(within(row).getByText("Phone")).toBeInTheDocument();
    expect(within(row).getByText("Suggested: Car service")).toBeInTheDocument();
    expect(within(row).getByText(/alerts@hdfcbank\.com/)).toBeInTheDocument();
    expect(
      within(row).getByRole("button", { name: "Accept" }),
    ).toBeInTheDocument();
    expect(
      within(row).getByRole("button", { name: "Ignore" }),
    ).toBeInTheDocument();
    expect(screen.getByText("1 to look at")).toBeInTheDocument();
  });

  it("accepts with the suggested Head in one action", () => {
    const onAcceptCandidate = vi.fn();
    renderStrip({ candidates: [CANDIDATE], onAcceptCandidate });

    // The suggested Head is already selected, so Accept is the one action.
    expect(screen.getByLabelText("Head for CAR SERVICE")).toHaveValue("h-car");
    fireEvent.click(screen.getByRole("button", { name: "Accept" }));

    expect(onAcceptCandidate).toHaveBeenCalledWith(CANDIDATE, "h-car");
  });

  it("sends a Head override when the owner picks another Head", () => {
    const onAcceptCandidate = vi.fn();
    renderStrip({ candidates: [CANDIDATE], onAcceptCandidate });

    fireEvent.change(screen.getByLabelText("Head for CAR SERVICE"), {
      target: { value: "h-fuel" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Accept" }));

    expect(onAcceptCandidate).toHaveBeenCalledWith(CANDIDATE, "h-fuel");
  });

  it("preselects a row's existing Head and keeps Keep enabled", () => {
    const onAssign = vi.fn();
    renderStrip({ transactions: [SORTED], onAssign });

    const select = screen.getByLabelText("Head for CAR SERVICE");
    expect(select).toHaveValue("h-car");
    // No placeholder-only state: the row already has a Head.
    expect(
      screen.getByRole("option", { name: "Car service" }),
    ).toBeInTheDocument();

    const keep = screen.getByRole("button", { name: "Keep" });
    expect(keep).toBeEnabled();
    fireEvent.click(keep);
    expect(onAssign).toHaveBeenCalledWith(SORTED, "h-car");
  });

  it("labels an SMS capture with an SMS source chip", () => {
    renderStrip({ candidates: [{ ...CANDIDATE, id: "c2", source: "sms" }] });

    expect(screen.getByText("SMS")).toBeInTheDocument();
  });

  it("ignores a candidate", () => {
    const onIgnoreCandidate = vi.fn();
    renderStrip({ candidates: [CANDIDATE], onIgnoreCandidate });

    fireEvent.click(screen.getByRole("button", { name: "Ignore" }));

    expect(onIgnoreCandidate).toHaveBeenCalledWith(CANDIDATE);
  });

  it("keeps the existing transaction rows alongside candidates", () => {
    renderStrip({ candidates: [CANDIDATE], transactions: [UNSORTED] });

    expect(screen.getByText("2 to look at")).toBeInTheDocument();
    expect(screen.getByTestId("finance-review-t-unsorted")).toBeInTheDocument();
    expect(
      screen.getByTestId("finance-review-candidate-c1"),
    ).toBeInTheDocument();
  });

  it("is quietly absent when there is nothing to review", () => {
    const { container } = renderStrip({});
    expect(container).toBeEmptyDOMElement();
  });
});
