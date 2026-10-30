import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../../api/finance");

import {
  createTransaction,
  deleteTransaction,
  fetchOverview,
  fetchSettings,
  fetchTrends,
  listAccounts,
  listBills,
  listHeads,
  listTransactions,
  updateSettings,
  updateTransaction,
} from "../../api/finance";
import { Money } from "../../pages/Money";
import { ToastProvider } from "../../ui";
import type {
  FinanceAccount,
  FinanceBill,
  FinanceHead,
  FinanceOverview,
  FinanceSettings,
  FinanceTransaction,
  FinanceTransactionList,
  FinanceTrends,
} from "../../types/finance";
import { getViewComponent } from "../../viewComponents";
import {
  FinanceOverviewView,
  type FinanceOverviewPayload,
} from "../../viewComponents/FinanceOverviewView";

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
    id: "h-dining",
    name: "Dining",
    sort_order: 1,
    is_archived: false,
    created_at: "2026-10-01T00:00:00Z",
    updated_at: "2026-10-01T00:00:00Z",
  },
];

function account(overrides: Partial<FinanceAccount> = {}): FinanceAccount {
  return {
    id: "a-bank",
    name: "HDFC",
    kind: "bank",
    institution: null,
    last4: null,
    balance_minor: 16230000,
    currency: "INR",
    is_archived: false,
    created_at: "2026-10-01T00:00:00Z",
    updated_at: "2026-10-01T00:00:00Z",
    ...overrides,
  };
}

function transaction(
  overrides: Partial<FinanceTransaction> = {},
): FinanceTransaction {
  return {
    id: "t-unsorted",
    occurred_on: "2026-10-30",
    amount_minor: 64000,
    my_share_minor: 64000,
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
    status: "posted",
    created_at: "2026-10-30T09:00:00Z",
    updated_at: "2026-10-30T09:00:00Z",
    ...overrides,
  };
}

function overview(overrides: Partial<FinanceOverview> = {}): FinanceOverview {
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
    accounts: [account()],
    bills: [],
    planned_tasks: [
      {
        task_id: "task-1",
        title: "Car servicing",
        planned_minor: 200000,
        due_on: "2026-11-02",
        head_id: null,
      },
    ],
    month: { month: "2026-10", total_minor: 4822600, one_off_minor: 529900 },
    ...overrides,
  };
}

function trends(overrides: Partial<FinanceTrends> = {}): FinanceTrends {
  return {
    total: [
      { month: "2026-05", total_minor: 6198000, one_off_minor: 0 },
      { month: "2026-06", total_minor: 5412000, one_off_minor: 250000 },
      { month: "2026-07", total_minor: 6345000, one_off_minor: 180000 },
      { month: "2026-08", total_minor: 6789000, one_off_minor: 220000 },
      { month: "2026-09", total_minor: 5930000, one_off_minor: 1850000 },
      { month: "2026-10", total_minor: 4822600, one_off_minor: 529900 },
    ],
    by_head: [
      {
        head_id: "h-dining",
        name: "Dining",
        total_minor: 421000,
        one_off_minor: 0,
      },
      {
        head_id: null,
        name: "Not sorted yet",
        total_minor: 308900,
        one_off_minor: 100000,
      },
    ],
    current_month_total_minor: 4822600,
    current_month_one_off_minor: 529900,
    ...overrides,
  };
}

const SETTINGS: FinanceSettings = {
  payday_day: 29,
  buffer_minor: 1000000,
  currency: "INR",
  created_at: "2026-10-01T00:00:00Z",
  updated_at: "2026-10-01T00:00:00Z",
};

const BILL: FinanceBill = {
  id: "b-1",
  name: "Netflix",
  amount_minor: 64900,
  due_on: "2026-11-03",
  next_due_on: "2026-11-03",
  recurrence: "monthly",
  is_active: true,
  head_id: null,
  account_id: null,
  currency: "INR",
  created_at: "2026-10-01T00:00:00Z",
  updated_at: "2026-10-01T00:00:00Z",
};

const LIST: FinanceTransactionList = {
  transactions: [
    transaction(),
    transaction({
      id: "t-fuel",
      merchant: "HP Petrol",
      head_id: "h-fuel",
      head_name: "Fuel",
      amount_minor: 240000,
      my_share_minor: 240000,
    }),
  ],
  count: 2,
  total_minor: 304000,
};

function renderMoney() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <Money />
      </ToastProvider>
    </QueryClientProvider>,
  );
}

function mockReads() {
  vi.mocked(fetchOverview).mockResolvedValue(overview());
  vi.mocked(listHeads).mockResolvedValue(HEADS);
  vi.mocked(listTransactions).mockResolvedValue(LIST);
  vi.mocked(fetchTrends).mockResolvedValue(trends());
  vi.mocked(listAccounts).mockResolvedValue([account()]);
  vi.mocked(listBills).mockResolvedValue([BILL]);
  vi.mocked(fetchSettings).mockResolvedValue(SETTINGS);
}

beforeEach(() => {
  vi.clearAllMocks();
  mockReads();
  vi.mocked(updateTransaction).mockResolvedValue(
    transaction({ head_id: "h-fuel" }),
  );
  vi.mocked(createTransaction).mockResolvedValue(
    transaction({
      id: "t-new",
      merchant: "Toit",
      amount_minor: 600000,
      my_share_minor: 200000,
    }),
  );
  vi.mocked(deleteTransaction).mockResolvedValue(undefined);
  vi.mocked(updateSettings).mockResolvedValue(SETTINGS);
});

describe("Money workspace", () => {
  it("renders the itemised Available and explains the number", async () => {
    renderMoney();

    expect(
      await screen.findByTestId("finance-available-value"),
    ).toHaveTextContent("₹1,29,561");
    expect(screen.getByText("Money in bank")).toBeInTheDocument();
    expect(screen.getByText("Card dues")).toBeInTheDocument();
    expect(screen.getByText("Bills due")).toBeInTheDocument();
    expect(screen.getByText("Planned task costs")).toBeInTheDocument();
    expect(screen.getByText("Buffer")).toBeInTheDocument();
    expect(screen.getByText(/until 29 Nov/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Why this number" }));
    expect(await screen.findByTestId("finance-why")).toHaveTextContent(
      "Not counted: expected salary",
    );
  });

  it("renders a negative Available honestly", async () => {
    vi.mocked(fetchOverview).mockResolvedValue(
      overview({ available_minor: -7000000 }),
    );
    renderMoney();

    const value = await screen.findByTestId("finance-available-value");
    expect(value).toHaveTextContent("−₹70,000");
    expect(value.className).toContain("text-accent-red");
  });

  it("assigns a Head from the review strip", async () => {
    renderMoney();

    const strip = await screen.findByTestId("finance-review");
    fireEvent.change(within(strip).getByLabelText("Head for Swiggy"), {
      target: { value: "h-fuel" },
    });
    fireEvent.click(within(strip).getByRole("button", { name: "Keep" }));

    await waitFor(() =>
      expect(updateTransaction).toHaveBeenCalledWith("t-unsorted", {
        head_id: "h-fuel",
        status: "posted",
      }),
    );
  });

  it("creates a shared expense with My share from the modal", async () => {
    renderMoney();
    await screen.findByTestId("finance-available-value");

    fireEvent.click(screen.getByRole("button", { name: "Add expense" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText("You paid"), {
      target: { value: "6000" },
    });
    fireEvent.change(within(dialog).getByLabelText("My share (optional)"), {
      target: { value: "2000" },
    });
    fireEvent.change(within(dialog).getByLabelText("Head"), {
      target: { value: "h-dining" },
    });
    fireEvent.click(
      within(dialog).getByRole("button", { name: "Add expense" }),
    );

    await waitFor(() =>
      expect(createTransaction).toHaveBeenCalledWith(
        expect.objectContaining({
          amount_minor: 600000,
          my_share_minor: 200000,
          head_id: "h-dining",
        }),
      ),
    );
    expect(await screen.findByText(/Expense added/)).toBeInTheDocument();
  });

  it("lists expenses with a total and hides the review strip when empty", async () => {
    vi.mocked(listTransactions).mockResolvedValue({
      transactions: [
        transaction({
          id: "t-1",
          merchant: "HP Petrol",
          head_id: "h-fuel",
          head_name: "Fuel",
        }),
      ],
      count: 1,
      total_minor: 64000,
    });
    renderMoney();

    expect(await screen.findByText("HP Petrol")).toBeInTheDocument();
    expect(screen.queryByTestId("finance-review")).toBeNull();
  });

  it("shows the empty state when there are no expenses", async () => {
    vi.mocked(listTransactions).mockResolvedValue({
      transactions: [],
      count: 0,
      total_minor: 0,
    });
    renderMoney();

    expect(await screen.findByText("No expenses yet.")).toBeInTheDocument();
  });

  it("saves payday and buffer settings", async () => {
    renderMoney();
    await screen.findByTestId("finance-settings");

    fireEvent.change(screen.getByLabelText("Payday day"), {
      target: { value: "5" },
    });
    fireEvent.change(screen.getByLabelText("Buffer (₹)"), {
      target: { value: "20000" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save settings" }));

    await waitFor(() =>
      expect(updateSettings).toHaveBeenCalledWith({
        payday_day: 5,
        buffer_minor: 2000000,
      }),
    );
  });

  it("shows a quiet error state when Available fails", async () => {
    vi.mocked(fetchOverview).mockRejectedValue(new Error("offline"));
    renderMoney();

    expect(await screen.findByText(/Money didn't load/)).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Try again" }),
    ).toBeInTheDocument();
  });

  it("filters the chart and the by-Head list together", async () => {
    renderMoney();
    const trendsCard = await screen.findByTestId("finance-trends");
    const byHead = within(trendsCard).getByTestId("finance-by-head");
    await within(byHead).findByText("₹7,299 total");

    // All: the current month, both Heads, descending.
    expect(within(trendsCard).getAllByText("₹48,226").length).toBeGreaterThan(
      0,
    );
    expect(within(byHead).getByText("Dining")).toBeInTheDocument();

    fireEvent.click(
      within(trendsCard).getByRole("button", { name: "One-off" }),
    );

    expect(
      within(trendsCard).getByRole("img", { name: /one-off/i }),
    ).toBeInTheDocument();
    expect(within(trendsCard).getAllByText("₹5,299").length).toBeGreaterThan(0);
    expect(within(byHead).getByText("₹1,000 total")).toBeInTheDocument();
    expect(within(byHead).queryByText("Dining")).toBeNull();
    expect(within(byHead).getByText("Not sorted yet")).toBeInTheDocument();

    fireEvent.click(
      within(trendsCard).getByRole("button", { name: "Regular" }),
    );

    expect(within(trendsCard).getAllByText("₹42,927").length).toBeGreaterThan(
      0,
    );
    expect(within(byHead).getByText("₹6,299 total")).toBeInTheDocument();
    expect(within(byHead).getByText("Dining")).toBeInTheDocument();
    expect(within(byHead).getByText("Not sorted yet")).toBeInTheDocument();
  });

  it("shows an honest empty state when there is no spending yet", async () => {
    vi.mocked(fetchTrends).mockResolvedValue({
      total: [],
      by_head: [],
      current_month_total_minor: 0,
      current_month_one_off_minor: 0,
    });
    renderMoney();

    expect(
      await screen.findByText("No spending recorded yet."),
    ).toBeInTheDocument();
  });

  it("shows an explicit trends error with a retry", async () => {
    vi.mocked(fetchTrends).mockRejectedValue(new Error("offline"));
    renderMoney();

    const trendsCard = await screen.findByTestId("finance-trends");
    expect(
      await within(trendsCard).findByText("Trends didn't load."),
    ).toBeInTheDocument();

    fireEvent.click(
      within(trendsCard).getByRole("button", { name: "Try again" }),
    );
    await waitFor(() => expect(fetchTrends).toHaveBeenCalledTimes(2));
  });

  it("renders the finance.overview payload in the Pane form", () => {
    render(
      <FinanceOverviewView
        payload={overview() as unknown as FinanceOverviewPayload}
      />,
    );

    expect(screen.getByTestId("finance-overview-view")).toBeInTheDocument();
    expect(screen.getByTestId("finance-available-value")).toHaveTextContent(
      "₹1,29,561",
    );
  });

  it("registers the finance.overview View Component", () => {
    expect(getViewComponent("finance.overview")).toBeTruthy();
  });

  it("registers the finance.trends View Component for the Pane", () => {
    expect(getViewComponent("finance.trends")).toMatchObject({
      id: "finance.trends",
      title: "Spending trends",
      form: "pane",
    });
  });
});
