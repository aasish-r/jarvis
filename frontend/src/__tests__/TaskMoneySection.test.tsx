import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../api/finance");

import {
  fetchOverview,
  getTaskBudget,
  listTransactions,
  putTaskBudget,
  updateTransaction,
} from "../api/finance";
import { TaskMoneySection } from "../components/TaskMoneySection";
import { ToastProvider } from "../ui";
import type {
  FinanceLinkedExpense,
  FinanceTaskBudget,
  FinanceTransaction,
  FinanceTransactionList,
} from "../types/finance";

function makeBudget(
  overrides: Partial<FinanceTaskBudget> = {},
): FinanceTaskBudget {
  return {
    task_id: "task-1",
    planned_minor: null,
    actual_minor: 0,
    variance_minor: null,
    planned_head_id: null,
    currency: "INR",
    linked_expenses: [],
    ...overrides,
  };
}

function makeExpense(
  overrides: Partial<FinanceLinkedExpense> = {},
): FinanceLinkedExpense {
  return {
    id: "exp-1",
    occurred_on: "2026-10-26",
    merchant: "Car service invoice",
    my_share_minor: 300000,
    direction: "expense",
    ...overrides,
  };
}

function makeTransaction(
  overrides: Partial<FinanceTransaction> = {},
): FinanceTransaction {
  return {
    id: "exp-2",
    occurred_on: "2026-10-20",
    amount_minor: 120000,
    my_share_minor: 120000,
    currency: "INR",
    direction: "expense",
    one_off: false,
    cashback: false,
    head_id: "h-fuel",
    head_name: "Fuel",
    account_id: null,
    account_name: null,
    merchant: "Indian Oil",
    note: null,
    task_id: null,
    source: "manual",
    status: "posted",
    title: null,
    tags: [],
    counterparty: null,
    counter_account_id: null,
    place: null,
    review_question: null,
    review_options: [],
    user_edited: false,
    evidence_count: 0,
    created_at: "2026-10-20T00:00:00Z",
    updated_at: "2026-10-20T00:00:00Z",
    ...overrides,
  };
}

function makeTransactionList(
  transactions: FinanceTransaction[],
): FinanceTransactionList {
  return {
    transactions,
    count: transactions.length,
    total_minor: transactions.reduce(
      (sum, transaction) => sum + transaction.my_share_minor,
      0,
    ),
  };
}

function overviewFixture() {
  return {
    available_minor: 12956100,
    currency: "INR",
    window: { start: "2026-10-30", end: "2026-11-29" },
    components: {
      money_on_hand_minor: 18450000,
      card_dues_minor: 1840000,
      bills_due_minor: 2453900,
      planned_task_costs_minor: 200000,
      buffer_minor: 1000000,
    },
    accounts: [],
    bills: [],
    planned_tasks: [],
    month: { month: "2026-10", total_minor: 0, one_off_minor: 0 },
  };
}

function renderSection(
  props: Partial<{
    taskId: string;
    taskStatus: string;
    hasDate: boolean;
    taskDate: string | null;
  }> = {},
) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <TaskMoneySection
          taskId={props.taskId ?? "task-1"}
          taskStatus={props.taskStatus ?? "scheduled"}
          hasDate={props.hasDate ?? true}
          taskDate={props.taskDate ?? null}
        />
      </ToastProvider>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.mocked(getTaskBudget).mockReset().mockResolvedValue(makeBudget());
  vi.mocked(putTaskBudget).mockReset().mockResolvedValue(makeBudget());
  vi.mocked(listTransactions)
    .mockReset()
    .mockResolvedValue(makeTransactionList([]));
  vi.mocked(updateTransaction).mockReset().mockResolvedValue(makeTransaction());
  vi.mocked(fetchOverview).mockReset().mockResolvedValue(overviewFixture());
});

describe("TaskMoneySection empty and loading", () => {
  it("shows a loading line while the budget read is in flight", () => {
    vi.mocked(getTaskBudget).mockReturnValue(new Promise(() => {}));
    renderSection();

    expect(screen.getByTestId("task-money-loading")).toBeInTheDocument();
    expect(screen.getByText("Money")).toBeInTheDocument();
  });

  it("shows only the add affordance when there is no plan and nothing linked", async () => {
    renderSection();

    expect(await screen.findByTestId("set-planned-cost")).toBeInTheDocument();
    expect(screen.getByText("No money on this task yet.")).toBeInTheDocument();
    expect(screen.queryByText("Actual")).not.toBeInTheDocument();
    expect(screen.queryByText("Variation")).not.toBeInTheDocument();
  });

  it("reports a failed budget read and retries", async () => {
    vi.mocked(getTaskBudget)
      .mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValueOnce(makeBudget());
    renderSection();

    expect(
      await screen.findByText("Couldn't load this task's money."),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));

    await waitFor(() => expect(getTaskBudget).toHaveBeenCalledTimes(2));
    expect(await screen.findByTestId("set-planned-cost")).toBeInTheDocument();
  });
});

describe("TaskMoneySection planned, actual and variance", () => {
  it("renders the plan, the actual sum and an over variance honestly", async () => {
    vi.mocked(getTaskBudget).mockResolvedValue(
      makeBudget({
        planned_minor: 200000,
        actual_minor: 300000,
        variance_minor: 100000,
        linked_expenses: [makeExpense()],
      }),
    );
    renderSection();

    expect(await screen.findByText("₹2,000")).toBeInTheDocument();
    expect(screen.getByText("₹1,000 over")).toBeInTheDocument();
    expect(screen.getByText("From 1 linked expense")).toBeInTheDocument();
    expect(
      screen.getByText(/INR · Counted in Available until done/),
    ).toBeInTheDocument();
    const linked = screen.getByTestId("linked-expense-exp-1");
    expect(linked).toHaveTextContent("Car service invoice");
    expect(linked).toHaveTextContent("26 Oct");
    expect(linked).toHaveTextContent("₹3,000");
  });

  it("says a plan is not counted yet when its date is past the payday window", async () => {
    vi.mocked(getTaskBudget).mockResolvedValue(
      makeBudget({ planned_minor: 200000, variance_minor: -200000 }),
    );
    renderSection({ taskDate: "2026-12-10" });

    expect(
      await screen.findByText(/Not counted yet — after the next payday/),
    ).toBeInTheDocument();
  });

  it("names the currency the budget uses", async () => {
    vi.mocked(getTaskBudget).mockResolvedValue(
      makeBudget({ planned_minor: 200000, variance_minor: -200000 }),
    );
    renderSection();

    expect(await screen.findByText(/INR/)).toBeInTheDocument();
  });

  it("says under when the actual is below the plan and on plan when equal", async () => {
    vi.mocked(getTaskBudget).mockResolvedValue(
      makeBudget({
        planned_minor: 300000,
        actual_minor: 200000,
        variance_minor: -100000,
      }),
    );
    const first = renderSection();
    expect(await screen.findByText("₹1,000 under")).toBeInTheDocument();
    first.unmount();

    vi.mocked(getTaskBudget).mockResolvedValue(
      makeBudget({
        planned_minor: 200000,
        actual_minor: 200000,
        variance_minor: 0,
      }),
    );
    renderSection();
    expect(await screen.findByText("On plan")).toBeInTheDocument();
  });

  it("counts an Actual even before a plan is set", async () => {
    vi.mocked(getTaskBudget).mockResolvedValue(
      makeBudget({
        actual_minor: 150000,
        linked_expenses: [makeExpense({ id: "exp-9", my_share_minor: 150000 })],
      }),
    );
    renderSection();

    expect(await screen.findByTestId("set-planned-cost")).toBeInTheDocument();
    expect(screen.getByText("Actual")).toBeInTheDocument();
    expect(screen.getAllByText("₹1,500").length).toBeGreaterThan(0);
    expect(screen.queryByTestId("task-money-variance")).not.toBeInTheDocument();
  });

  it("shows a refund as a negative contribution in the linked list", async () => {
    vi.mocked(getTaskBudget).mockResolvedValue(
      makeBudget({
        planned_minor: 500000,
        actual_minor: 450000,
        variance_minor: -50000,
        linked_expenses: [
          makeExpense({
            id: "exp-refund",
            direction: "refund",
            my_share_minor: 50000,
          }),
        ],
      }),
    );
    renderSection();

    const linked = await screen.findByTestId("linked-expense-exp-refund");
    expect(linked).toHaveTextContent("refund");
    expect(linked).toHaveTextContent("−₹500");
  });
});

describe("TaskMoneySection plan writes", () => {
  it("sets a planned cost in minor units from a rupee input", async () => {
    vi.mocked(putTaskBudget).mockResolvedValue(
      makeBudget({ planned_minor: 240000, variance_minor: 0 }),
    );
    renderSection();

    fireEvent.click(await screen.findByTestId("set-planned-cost"));
    const input = screen.getByLabelText(/planned cost in rupees/i);
    fireEvent.change(input, { target: { value: "2,400" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() =>
      expect(putTaskBudget).toHaveBeenCalledWith("task-1", {
        planned_minor: 240000,
      }),
    );
  });

  it("clears the plan by sending planned_minor null", async () => {
    vi.mocked(getTaskBudget).mockResolvedValue(
      makeBudget({ planned_minor: 200000, variance_minor: 0 }),
    );
    renderSection();

    fireEvent.click(await screen.findByLabelText("Edit planned cost"));
    fireEvent.click(screen.getByRole("button", { name: "Clear" }));

    await waitFor(() =>
      expect(putTaskBudget).toHaveBeenCalledWith("task-1", {
        planned_minor: null,
      }),
    );
  });

  it("does not send an invalid amount and explains the expected shape", async () => {
    renderSection();

    fireEvent.click(await screen.findByTestId("set-planned-cost"));
    const input = screen.getByLabelText(/planned cost in rupees/i);
    fireEvent.change(input, { target: { value: "twelve" } });

    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
    expect(putTaskBudget).not.toHaveBeenCalled();
  });
});

describe("TaskMoneySection linked expenses", () => {
  it("unlinks a linked expense through the transaction patch", async () => {
    vi.mocked(getTaskBudget).mockResolvedValue(
      makeBudget({
        planned_minor: 200000,
        actual_minor: 300000,
        variance_minor: 100000,
        linked_expenses: [makeExpense()],
      }),
    );
    renderSection();

    fireEvent.click(
      await screen.findByRole("button", {
        name: "Unlink Car service invoice",
      }),
    );

    await waitFor(() =>
      expect(updateTransaction).toHaveBeenCalledWith("exp-1", {
        task_id: null,
        my_share_minor: 300000,
      }),
    );
  });

  it("links an unlinked expense through the transaction patch", async () => {
    vi.mocked(listTransactions).mockResolvedValue(
      makeTransactionList([makeTransaction()]),
    );
    renderSection();

    fireEvent.click(await screen.findByTestId("link-expense"));
    expect(
      await screen.findByTestId("finance-link-picker"),
    ).toBeInTheDocument();
    expect(await screen.findByText("Indian Oil")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Link Indian Oil" }));

    await waitFor(() =>
      expect(updateTransaction).toHaveBeenCalledWith("exp-2", {
        task_id: "task-1",
        my_share_minor: 120000,
      }),
    );
  });

  it("keeps My share on unlink and offers an undo that restores the link", async () => {
    vi.mocked(getTaskBudget).mockResolvedValue(
      makeBudget({
        planned_minor: 200000,
        linked_expenses: [makeExpense()],
      }),
    );
    renderSection();

    fireEvent.click(
      await screen.findByRole("button", {
        name: "Unlink Car service invoice",
      }),
    );

    const undo = await screen.findByRole("button", { name: "Undo" });
    fireEvent.click(undo);

    await waitFor(() => expect(updateTransaction).toHaveBeenCalledTimes(2));
    expect(vi.mocked(updateTransaction).mock.calls[1][1]).toEqual({
      task_id: "task-1",
      my_share_minor: 300000,
    });
  });

  it("explains when a write fails and keeps the rest of the section usable", async () => {
    vi.mocked(getTaskBudget).mockResolvedValue(
      makeBudget({
        planned_minor: 200000,
        actual_minor: 300000,
        variance_minor: 100000,
        linked_expenses: [makeExpense()],
      }),
    );
    vi.mocked(updateTransaction).mockRejectedValueOnce(new Error("offline"));
    renderSection();

    fireEvent.click(
      await screen.findByRole("button", {
        name: "Unlink Car service invoice",
      }),
    );

    expect(
      await screen.findByText("Couldn't unlink that expense. Try again."),
    ).toBeInTheDocument();
    expect(screen.getByText("₹2,000")).toBeInTheDocument();
  });
});
