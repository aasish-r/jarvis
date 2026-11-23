import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type {
  FinanceReviewPayload,
  FinanceTransaction,
} from "../../types/finance";
import {
  ViewActionsProvider,
  type ViewActions,
} from "../../viewComponents/ViewActionsContext";
import { ViewComponentHost } from "../../viewComponents/ViewComponentHost";
import { getViewComponent } from "../../viewComponents/registry";
import "../../viewComponents";

function row(over: Partial<FinanceTransaction> = {}): FinanceTransaction {
  return {
    id: "t-fuel",
    occurred_on: "2026-11-12",
    amount_minor: 388300,
    my_share_minor: 388300,
    currency: "INR",
    direction: "expense",
    one_off: false,
    cashback: false,
    head_id: null,
    head_name: null,
    account_id: "a-hdfc",
    account_name: "HDFC Bank",
    merchant: "Sri Sita Rama Fuels",
    note: null,
    task_id: null,
    source: "gmail",
    status: "needs_review",
    title: "Fuel at Sri Sita Rama Fuels",
    tags: ["vizag-trip"],
    counterparty: "Sri Sita Rama Fuels",
    counter_account_id: null,
    place: "Visakhapatnam",
    review_question: "₹3,883 at Sri Sita Rama Fuels — fuel or travel?",
    review_options: [
      { label: "Fuel", patch: { head: "Fuel" } },
      { label: "Travel", patch: { head: "Travel" } },
    ],
    user_edited: false,
    evidence_count: 1,
    created_at: "2026-11-12T10:00:00Z",
    updated_at: "2026-11-12T10:00:00Z",
    ...over,
  };
}

function payload(
  over: Partial<FinanceReviewPayload> = {},
): FinanceReviewPayload {
  const transaction = over.transaction ?? row();
  return {
    transaction,
    account: {
      id: "a-hdfc",
      name: "HDFC Bank",
      institution: "HDFC Bank",
      last4: "9556",
      kind: "credit_card",
      discovered: false,
      is_archived: false,
    },
    question: transaction.review_question,
    options: transaction.review_options,
    ref: { type: "row", id: transaction.id },
    asks_account: false,
    waiting_count: 1,
    evidence: [
      {
        id: "e1",
        source: "gmail",
        kind: "card_alert",
        sender: "alerts@hdfcbank.net",
        subject: "Transaction alert for your HDFC Bank card",
        received_at: "2026-11-12T10:00:00Z",
        summary: "HDFC Bank card alert · ₹3,883 · Sri Sita Rama Fuels",
        url: "https://mail.google.com/mail/u/0/#all/abc",
      },
    ],
    answered: false,
    removed: false,
    open_count: 3,
    can_teach_payee: true,
    payee_waiting_count: 0,
    ...over,
  };
}

function renderView(
  viewPayload: FinanceReviewPayload = payload(),
  invokeAction: ViewActions["invokeAction"] = vi.fn(async () => ({
    status: "executed",
  })),
) {
  const actions: ViewActions = {
    approvePending: vi.fn(async () => {}),
    rejectPending: vi.fn(async () => {}),
    undoAction: vi.fn(async () => {}),
    invokeAction,
  };
  render(
    <ViewActionsProvider value={actions}>
      <ViewComponentHost componentId="finance.review" payload={viewPayload} />
    </ViewActionsProvider>,
  );
  return invokeAction;
}

describe("finance.review View Component", () => {
  it("is registered for the Pane with the answer action on the panel tap", () => {
    const def = getViewComponent("finance.review");
    expect(def?.form).toBe("pane");
    expect(def?.actions?.answer?.capability).toBe("finance.answer_review");
  });

  it("shows the payment, its current classification, the question and the evidence", () => {
    renderView();
    const view = screen.getByTestId("finance-review-view");

    expect(view).toHaveTextContent("Needs a look");
    expect(view).toHaveTextContent("Fuel at Sri Sita Rama Fuels");
    expect(view).toHaveTextContent("−₹3,883");
    expect(view).toHaveTextContent("12 Nov · HDFC Bank ••9556 · Visakhapatnam");
    expect(view).toHaveTextContent("Expense");
    expect(view).toHaveTextContent("#vizag-trip");
    expect(view).toHaveTextContent(
      "₹3,883 at Sri Sita Rama Fuels — fuel or travel?",
    );
    const evidence = screen.getByTestId("finance-review-evidence");
    expect(evidence).toHaveTextContent(
      "Transaction alert for your HDFC Bank card",
    );
    expect(evidence).toHaveTextContent(
      "HDFC Bank card alert · ₹3,883 · Sri Sita Rama Fuels",
    );
    expect(
      within(evidence).getByRole("link", { name: "Open in Gmail" }),
    ).toHaveAttribute("href", "https://mail.google.com/mail/u/0/#all/abc");
  });

  it("reads My share: ₹0 is the unsigned muted total, 'Not yours' in the meta", () => {
    renderView(
      payload({
        transaction: row({ my_share_minor: 0, note: "for dad" }),
      }),
    );
    const view = screen.getByTestId("finance-review-view");
    const amount = within(view).getByText("₹3,883");
    expect(amount.className).toContain("text-text-muted");
    expect(view).not.toHaveTextContent("−₹");
    expect(view).toHaveTextContent("Visakhapatnam · Not yours");
    expect(view).not.toHaveTextContent("for dad");
  });

  it("reads a partial share as −My share with 'of ₹total'", () => {
    renderView(payload({ transaction: row({ my_share_minor: 100000 }) }));
    const view = screen.getByTestId("finance-review-view");
    expect(view).toHaveTextContent("−₹1,000");
    expect(view).toHaveTextContent("Visakhapatnam · of ₹3,883");
  });

  it("answers in one tap through the answer action", async () => {
    const invoke = renderView();

    fireEvent.click(screen.getByRole("button", { name: "Travel" }));

    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith("finance.review", "answer", {
        expense_id: "t-fuel",
        answer: "Travel",
      }),
    );
  });

  it("offers Always for the payee and sends for_payee only when it is on", async () => {
    const invoke = renderView();

    const toggle = screen.getByRole("switch", {
      name: "Always for Sri Sita Rama Fuels",
    });
    expect(toggle).toHaveAttribute("aria-checked", "false");
    fireEvent.click(toggle);
    fireEvent.click(screen.getByRole("button", { name: "Travel" }));

    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith("finance.review", "answer", {
        expense_id: "t-fuel",
        answer: "Travel",
        for_payee: true,
      }),
    );
  });

  it("answers a payee group for the payee unless switched off", async () => {
    const invoke = renderView(
      payload({
        payee_waiting_count: 4,
        transaction: row({ payee_question: true }),
      }),
    );

    expect(screen.getByText("4 more from Sri Sita Rama Fuels")).toBeVisible();
    const toggle = screen.getByRole("switch", {
      name: "Always for Sri Sita Rama Fuels",
    });
    expect(toggle).toHaveAttribute("aria-checked", "true");
    fireEvent.click(toggle);
    fireEvent.click(screen.getByRole("button", { name: "Travel" }));

    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith("finance.review", "answer", {
        expense_id: "t-fuel",
        answer: "Travel",
        for_payee: false,
      }),
    );
  });

  it("teaches the payee by default on a lone payee question too", async () => {
    const invoke = renderView(
      payload({ transaction: row({ payee_question: true }) }),
    );

    expect(screen.queryByText(/more from/)).toBeNull();
    expect(
      screen.getByRole("switch", { name: "Always for Sri Sita Rama Fuels" }),
    ).toHaveAttribute("aria-checked", "true");
    fireEvent.click(screen.getByRole("button", { name: "Travel" }));

    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith("finance.review", "answer", {
        expense_id: "t-fuel",
        answer: "Travel",
        for_payee: true,
      }),
    );
  });

  it("says one more from the payee in the singular", () => {
    renderView(payload({ payee_waiting_count: 1 }));

    expect(screen.getByText("1 more from Sri Sita Rama Fuels")).toBeVisible();
  });

  it("hides the payee rule on an account question", () => {
    renderView(
      payload({
        asks_account: true,
        can_teach_payee: false,
        ref: { type: "account", id: "a-hdfc" },
      }),
    );

    expect(screen.queryByRole("switch")).toBeNull();
    expect(screen.queryByText(/more from/)).toBeNull();
  });

  it("starts the payee toggle off again when the panel moves to another row", () => {
    const view = (id: string) => (
      <ViewActionsProvider
        value={{
          approvePending: vi.fn(async () => {}),
          rejectPending: vi.fn(async () => {}),
          undoAction: vi.fn(async () => {}),
          invokeAction: vi.fn(async () => ({ status: "executed" })),
        }}
      >
        <ViewComponentHost
          componentId="finance.review"
          payload={payload({ transaction: row({ id }) })}
        />
      </ViewActionsProvider>
    );
    const { rerender } = render(view("t-one"));
    fireEvent.click(screen.getByRole("switch"));
    expect(screen.getByRole("switch")).toHaveAttribute("aria-checked", "true");

    rerender(view("t-two"));

    expect(screen.getByRole("switch")).toHaveAttribute("aria-checked", "false");
  });

  it("asks an account question with how many payments wait on it", () => {
    const transaction = row({
      review_question: "Is HDFC Bank ••9556 yours?",
      review_options: [
        { label: "Yes, mine", patch: { account_answer: "mine" } },
      ],
    });
    renderView(
      payload({
        transaction,
        asks_account: true,
        waiting_count: 44,
        ref: { type: "account", id: "a-hdfc" },
      }),
    );

    expect(screen.getByText("Is HDFC Bank ••9556 yours?")).toBeInTheDocument();
    expect(screen.getByText("44 payments wait on this.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Yes, mine" })).toBeEnabled();
    expect(screen.queryByRole("button", { name: "Not mine" })).toBeNull();
  });

  it("says a failed answer didn't save and keeps the answers", async () => {
    renderView(
      payload(),
      vi.fn(async () => {
        throw new Error("422");
      }),
    );

    fireEvent.click(screen.getByRole("button", { name: "Fuel" }));

    expect(
      await screen.findByText(
        "That answer didn't save. Try again, or tell me in chat.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Fuel" })).toBeEnabled();
  });

  it("shows a settled row without answers once nothing is left", () => {
    renderView(
      payload({
        transaction: row({ status: "posted", head_name: "Fuel" }),
        options: [],
        answered: true,
        ref: null,
        open_count: 0,
      }),
    );

    expect(screen.getByTestId("finance-review-view")).toHaveTextContent(
      "Answered — it no longer needs a look. That's every Money question answered.",
    );
    expect(screen.queryByRole("button", { name: "Fuel" })).toBeNull();
  });
});
