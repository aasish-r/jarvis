import {
  act,
  cleanup,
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
  applyPayeeRule,
  undoPayeeRule,
  createRule,
  createTransaction,
  deleteRule,
  deleteTransaction,
  disconnectGmail,
  fetchGmailConnection,
  fetchHoldings,
  fetchLoans,
  fetchMonth,
  fetchOverview,
  fetchWallets,
  fetchSettings,
  getGmailConnectUrl,
  getTrends,
  listAccounts,
  listBills,
  listHeads,
  listOccasions,
  dismissOccasion,
  restoreOccasion,
  listRules,
  listTransactionEvidence,
  listTransactions,
  restoreTransaction,
  updateAccount,
  updateSettings,
  updateTransaction,
} from "../../api/finance";
import { MemoryRouter, useLocation, useNavigate } from "react-router-dom";
import { ConversationRevealContext } from "../../components/conversationReveal";
import {
  ConversationSpineContext,
  type ConversationState,
} from "../../components/useConversationSpine";
import { todayLocalIso } from "../../lib/dates";
import { formatMonthLong, monthOf, shiftMonth } from "../../lib/money";
import { Money } from "../../pages/Money";
import { ConfirmProvider, ToastProvider } from "../../ui";
import type {
  FinanceAccount,
  FinanceBill,
  FinanceEvidence,
  FinanceGmailConnection,
  FinanceHead,
  FinanceHoldings,
  FinanceLoans,
  FinanceWallets,
  FinanceMonth,
  FinanceOverview,
  FinancePayeeRule,
  FinanceSettings,
  FinanceTransaction,
  FinanceTransactionFilters,
  FinanceTrends,
} from "../../types/finance";
import { getViewComponent } from "../../viewComponents";
import {
  FinanceOverviewView,
  type FinanceOverviewPayload,
} from "../../viewComponents/FinanceOverviewView";

const THIS_MONTH = monthOf(todayLocalIso());
const TODAY = todayLocalIso();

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
    id: "a-hdfc",
    name: "HDFC",
    kind: "bank",
    institution: "HDFC Bank",
    last4: "2210",
    balance_minor: 16230000,
    currency: "INR",
    is_archived: false,
    discovered: false,
    balance_as_of: null,
    created_at: "2026-10-01T00:00:00Z",
    updated_at: "2026-10-01T00:00:00Z",
    ...overrides,
  };
}

const ACCOUNTS: FinanceAccount[] = [
  account(),
  account({
    id: "a-icici",
    name: "ICICI",
    last4: "7781",
    institution: "ICICI Bank",
    discovered: true,
  }),
];

function transaction(
  overrides: Partial<FinanceTransaction> = {},
): FinanceTransaction {
  return {
    id: "t-fuel",
    occurred_on: TODAY,
    amount_minor: 240000,
    my_share_minor: 240000,
    currency: "INR",
    direction: "expense",
    one_off: false,
    cashback: false,
    head_id: "h-fuel",
    head_name: "Fuel",
    account_id: "a-hdfc",
    account_name: "HDFC",
    merchant: "SRI SITA RAMA FUELS",
    note: null,
    task_id: null,
    source: "gmail",
    status: "posted",
    title: "Fuel at Sri Sita Rama Fuels",
    tags: ["car"],
    counterparty: "Sri Sita Rama Fuels",
    counter_account_id: null,
    place: "Visakhapatnam",
    review_question: null,
    review_options: [],
    user_edited: false,
    evidence_count: 1,
    created_at: `${TODAY}T09:00:00Z`,
    updated_at: `${TODAY}T09:00:00Z`,
    ...overrides,
  };
}

const FUEL = transaction();
const UNNAMED = transaction({
  id: "t-unnamed",
  title: null,
  merchant: null,
  head_id: null,
  head_name: null,
  tags: [],
  place: null,
  amount_minor: 9900,
  my_share_minor: 9900,
});
const TRANSFER = transaction({
  id: "t-transfer",
  occurred_on: shiftDay(TODAY, -1),
  direction: "transfer",
  title: "Moved to ICICI",
  head_id: null,
  head_name: null,
  tags: [],
  place: null,
  amount_minor: 5000000,
  my_share_minor: 5000000,
  counter_account_id: "a-icici",
});
const SIP = transaction({
  id: "t-sip",
  occurred_on: shiftDay(TODAY, -1),
  direction: "investment",
  title: "SIP · Parag Parikh Flexi Cap",
  counterparty: "Zerodha",
  head_id: null,
  head_name: null,
  tags: [],
  place: null,
  amount_minor: 1000000,
  my_share_minor: 1000000,
});
const REVIEW = transaction({
  id: "t-review",
  occurred_on: shiftDay(TODAY, -1),
  direction: "expense",
  status: "needs_review",
  title: "Payment to Rajesh K",
  head_id: null,
  head_name: null,
  tags: ["rent-maybe"],
  place: null,
  amount_minor: 8000000,
  my_share_minor: 4000000,
  review_question: "Is ₹80,000 to Rajesh K yours?",
  review_options: [
    { label: "Yes, a transfer to me", patch: { direction: "transfer" } },
    { label: "No, it's rent", patch: { head: "Rent" } },
  ],
});

const FEED_ROWS = [FUEL, UNNAMED, REVIEW, TRANSFER, SIP];

function shiftDay(iso: string, days: number): string {
  const date = new Date(`${iso}T12:00:00`);
  date.setDate(date.getDate() + days);
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

function month(overrides: Partial<FinanceMonth> = {}): FinanceMonth {
  return {
    month: THIS_MONTH,
    currency: "INR",
    spent_minor: 4822600,
    invested_minor: 1000000,
    income_minor: 15000000,
    moved_minor: 5000000,
    needs_review_count: 1,
    needs_review_minor: 8000000,
    by_head: [
      { head_id: "h-fuel", name: "Fuel", spent_minor: 240000 },
      { head_id: "h-dining", name: "Dining", spent_minor: 120000 },
      { head_id: null, name: "Not sorted yet", spent_minor: 9900 },
    ],
    invested_by_platform: [{ platform: "Zerodha", amount_minor: 1000000 }],
    top_tags: [
      {
        tag: "vizag-trip",
        spent_minor: 1200000,
        first_on: "2026-11-11",
        last_on: "2026-11-15",
      },
    ],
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
    planned_tasks: [],
    month: { month: "2026-11", total_minor: 4822600, one_off_minor: 0 },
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
  payee_match_key: null,
  paid_on: null,
  benefit_rule: null,
  value: null,
  renewal_prompt: "on",
  created_at: "2026-10-01T00:00:00Z",
  updated_at: "2026-10-01T00:00:00Z",
};

const RULE: FinancePayeeRule = {
  id: "r-1",
  match_key: "sri sita rama fuels",
  label: "Sri Sita Rama Fuels",
  head_id: "h-fuel",
  direction: "expense",
  tags: ["car"],
  title: null,
  created_at: "2026-11-01T00:00:00Z",
  updated_at: "2026-11-01T00:00:00Z",
};

const EVIDENCE: FinanceEvidence[] = [
  {
    id: "e-1",
    source: "gmail",
    kind: "card_alert",
    sender: "alerts@hdfcbank.net",
    subject: "You've spent Rs 2,400 on your HDFC card",
    received_at: `${TODAY}T09:01:00Z`,
    summary: null,
    url: "https://mail.google.com/mail/?authuser=owner%40example.com#all/18c0ffee",
  },
  {
    id: "e-2",
    source: "gmail",
    kind: "merchant_receipt",
    sender: "noreply@fuel.example",
    subject: "Your fuel receipt",
    received_at: `${TODAY}T09:05:00Z`,
    summary: null,
    url: null,
  },
];

function gmail(
  overrides: Partial<FinanceGmailConnection> = {},
): FinanceGmailConnection {
  return {
    status: "active",
    email: "owner@example.com",
    last_synced_at: new Date(Date.now() - 4 * 60_000).toISOString(),
    backfill: { state: "done", imported: 312, window_start: "2026-05-16" },
    ...overrides,
  };
}

/** Six months of spending ending this month: 10k, 20k ... 60k. */
function trends(count = 6): FinanceTrends {
  return {
    total: Array.from({ length: count }, (_, index) => ({
      month: shiftMonth(THIS_MONTH, index - (count - 1)),
      total_minor: (index + 1) * 1_000_000,
      one_off_minor: 0,
    })),
    by_head: [],
    current_month_total_minor: count * 1_000_000,
    current_month_one_off_minor: 0,
  };
}

function lastTrendsFilters() {
  const calls = vi.mocked(getTrends).mock.calls;
  return calls[calls.length - 1]?.[0] ?? {};
}

function mockFeed(rows: FinanceTransaction[]) {
  vi.mocked(listTransactions).mockImplementation(async () => ({
    transactions: rows,
    count: rows.length,
    total_minor: 0,
  }));
}

/** The page's all-months "Needs a look" count read (one row, total only). */
function isWaitingCount(filters: FinanceTransactionFilters | undefined) {
  return filters?.needs_review === true && filters.limit === 1;
}

function lastFeedFilters(): FinanceTransactionFilters {
  const calls = vi
    .mocked(listTransactions)
    .mock.calls.filter(([filters]) => !isWaitingCount(filters));
  return calls[calls.length - 1]?.[0] ?? {};
}

function mockReads() {
  vi.mocked(getTrends).mockImplementation(async (filters) =>
    trends(filters?.months ?? 6),
  );
  vi.mocked(fetchMonth).mockResolvedValue(month());
  vi.mocked(fetchOverview).mockResolvedValue(overview());
  vi.mocked(listHeads).mockResolvedValue(HEADS);
  mockFeed(FEED_ROWS);
  vi.mocked(listAccounts).mockResolvedValue(ACCOUNTS);
  vi.mocked(listBills).mockResolvedValue([BILL]);
  vi.mocked(fetchSettings).mockResolvedValue(SETTINGS);
  vi.mocked(listRules).mockResolvedValue([RULE]);
  vi.mocked(fetchGmailConnection).mockResolvedValue(gmail());
  vi.mocked(listTransactionEvidence).mockResolvedValue(EVIDENCE);
  vi.mocked(fetchHoldings).mockResolvedValue(null);
  vi.mocked(fetchLoans).mockResolvedValue(null);
  vi.mocked(fetchWallets).mockResolvedValue(null);
  vi.mocked(listOccasions).mockResolvedValue([]);
}

let queryClient: QueryClient;

// The Conversation spine Money opens a "Needs a look" row into. Only the seed
// is used; the review itself is the `finance.review` Pane's own test.
const startMoneyReview = vi.fn();
const revealConversation = vi.fn();

/** Where the router is, plus a Back button, so a test can follow navigation. */
function LocationProbe() {
  const location = useLocation();
  const navigate = useNavigate();
  return (
    <>
      <p data-testid="location">{location.pathname + location.search}</p>
      <button type="button" onClick={() => navigate(-1)}>
        Back
      </button>
    </>
  );
}

function renderMoney(initialEntries: string[] = ["/money"]) {
  queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const spine = { startMoneyReview } as unknown as ConversationState;
  return render(
    <MemoryRouter initialEntries={initialEntries}>
      <LocationProbe />
      <ConversationSpineContext.Provider value={spine}>
        <ConversationRevealContext.Provider value={revealConversation}>
          <QueryClientProvider client={queryClient}>
            <ToastProvider>
              <ConfirmProvider>
                <Money />
              </ConfirmProvider>
            </ToastProvider>
          </QueryClientProvider>
        </ConversationRevealContext.Provider>
      </ConversationSpineContext.Provider>
    </MemoryRouter>,
  );
}

async function findRow(id: string) {
  return screen.findByTestId(`money-row-${id}`);
}

beforeEach(() => {
  vi.clearAllMocks();
  mockReads();
  startMoneyReview.mockResolvedValue({ status: "executed", views: [] });
  vi.mocked(updateTransaction).mockImplementation(async (id, body) => ({
    ...transaction({ id }),
    ...(body as Partial<FinanceTransaction>),
  }));
  vi.mocked(createTransaction).mockResolvedValue(
    transaction({ id: "t-new", amount_minor: 500000, my_share_minor: 500000 }),
  );
  vi.mocked(deleteTransaction).mockResolvedValue(undefined);
  vi.mocked(restoreTransaction).mockResolvedValue(FUEL);
  vi.mocked(updateSettings).mockResolvedValue(SETTINGS);
  vi.mocked(updateAccount).mockResolvedValue(ACCOUNTS[1]);
  vi.mocked(deleteRule).mockResolvedValue(undefined);
  vi.mocked(createRule).mockResolvedValue(RULE);
  vi.mocked(disconnectGmail).mockResolvedValue(undefined);
  vi.mocked(getGmailConnectUrl).mockResolvedValue("#gmail-consent");
  vi.mocked(applyPayeeRule).mockResolvedValue({
    rule: RULE,
    applied_count: 4,
    undo_token: "u-1",
  });
  vi.mocked(undoPayeeRule).mockResolvedValue(true);
});

describe("Money header and month", () => {
  it("shows the month, the Gmail status and the cash-flow summary", async () => {
    renderMoney();

    expect(
      await screen.findByRole("heading", { name: "Money" }),
    ).toBeInTheDocument();
    expect(screen.getByTestId("money-month-label")).toHaveTextContent(
      /\w+ \d{4}/,
    );
    expect(await screen.findByTestId("money-spent")).toHaveTextContent(
      "₹48,226",
    );
    expect(screen.getByTestId("money-invested")).toHaveTextContent("₹10,000");
    expect(screen.getByTestId("money-came-in")).toHaveTextContent("₹1,50,000");
    expect(screen.getByTestId("money-moved")).toHaveTextContent("₹50,000");
    expect(await screen.findByTestId("money-gmail-status")).toHaveTextContent(
      "Gmail synced 4m ago",
    );
    expect(fetchMonth).toHaveBeenCalledWith(THIS_MONTH);
  });

  it("steps to the previous month and back", async () => {
    renderMoney();
    await findRow("t-fuel");

    expect(screen.getByRole("button", { name: "Next month" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Previous month" }));

    const previous = shiftMonth(THIS_MONTH, -1);
    await waitFor(() => expect(fetchMonth).toHaveBeenCalledWith(previous));
    await waitFor(() => expect(lastFeedFilters().month).toBe(previous));
    expect(screen.getByRole("button", { name: "Next month" })).toBeEnabled();
  });

  it("says Gmail needs re-consent and hides the chip when Gmail isn't shipped", async () => {
    vi.mocked(fetchGmailConnection).mockResolvedValue(
      gmail({ status: "reauth_required" }),
    );
    const { unmount } = renderMoney();
    expect(await screen.findByTestId("money-gmail-status")).toHaveTextContent(
      "Gmail needs re-consent",
    );
    unmount();

    vi.mocked(fetchGmailConnection).mockResolvedValue(null);
    renderMoney();
    await findRow("t-fuel");
    expect(screen.queryByTestId("money-gmail-status")).not.toBeInTheDocument();
  });

  it("says what is waiting on the owner under Spent, and opens it in one tap", async () => {
    renderMoney();
    const spent = await screen.findByTestId("money-spent");
    const waiting = within(spent).getByRole("button", {
      name: "+ ₹80,000 waiting on you",
    });
    await findRow("t-fuel");

    fireEvent.click(waiting);
    await waitFor(() => expect(lastFeedFilters().needs_review).toBe(true));
    expect(
      screen.getByRole("button", { name: "Needs a look (1)" }),
    ).toHaveAttribute("aria-pressed", "true");
  });

  it("shows family money as one quiet line, sent and received apart", async () => {
    vi.mocked(fetchMonth).mockResolvedValue(
      month({ family_sent_minor: 2000000, family_received_minor: 500000 }),
    );
    renderMoney();
    const family = await screen.findByTestId("money-family");
    expect(family).toHaveTextContent("Family");
    expect(family).toHaveTextContent("₹20,000 sent · ₹5,000 received");
    // Never folded into Spent or Came in.
    expect(screen.getByTestId("money-spent")).toHaveTextContent("₹48,226");
    expect(screen.getByTestId("money-came-in")).toHaveTextContent("₹1,50,000");
  });

  it("shows no family line in a month without family money", async () => {
    renderMoney();
    await screen.findByTestId("money-spent");
    expect(screen.queryByTestId("money-family")).not.toBeInTheDocument();
  });

  it("offers the estimate as the one waiting button, and opens the waiting feed", async () => {
    vi.mocked(fetchMonth).mockResolvedValue(
      month({ probably_spending_minor: 4200000, probably_spending_count: 3 }),
    );
    renderMoney();
    const spent = await screen.findByTestId("money-spent");
    const probably = within(spent).getByTestId("money-probably");
    expect(probably).toHaveTextContent("probably + ₹42,000 waiting on you");
    expect(probably).toHaveAttribute(
      "title",
      expect.stringContaining("estimate"),
    );
    // Still exactly one button, and Spent itself does not move.
    expect(within(spent).getAllByRole("button")).toHaveLength(1);
    expect(within(spent).queryByText(/^\+ ₹80,000/)).not.toBeInTheDocument();
    expect(spent).toHaveTextContent("₹48,226");
    await findRow("t-fuel");

    fireEvent.click(probably);
    await waitFor(() => expect(lastFeedFilters().needs_review).toBe(true));
  });

  it("falls back to the plain waiting line when nothing is probably spending", async () => {
    vi.mocked(fetchMonth).mockResolvedValue(
      month({ probably_spending_minor: 0, probably_spending_count: 0 }),
    );
    renderMoney();
    const spent = await screen.findByTestId("money-spent");
    expect(
      within(spent).queryByTestId("money-probably"),
    ).not.toBeInTheDocument();
    expect(
      within(spent).getByRole("button", { name: "+ ₹80,000 waiting on you" }),
    ).toBeInTheDocument();
  });

  it("hides the waiting line when nothing is waiting", async () => {
    vi.mocked(fetchMonth).mockResolvedValue(
      month({ needs_review_count: 0, needs_review_minor: 0 }),
    );
    renderMoney();
    const spent = await screen.findByTestId("money-spent");
    expect(within(spent).queryByRole("button")).not.toBeInTheDocument();
  });

  it("shows a quiet error when the month read fails", async () => {
    vi.mocked(fetchMonth).mockRejectedValue(new Error("boom"));
    renderMoney();

    expect(await screen.findByTestId("money-month-error")).toHaveTextContent(
      "This month didn't load.",
    );
    // The feed still renders under a failed summary.
    expect(await findRow("t-fuel")).toBeInTheDocument();
  });
});

const AFTER_SALARY = {
  window: { start: "2026-11-29", end: "2026-12-29" },
  salary_minor: 24700000,
  salary_seen_on: "2026-11-27",
  salary_stated: false,
  bills: [
    {
      id: "b-rent",
      name: "Rent",
      amount_minor: 3000000,
      due_on: "2026-12-05",
      recurrence: "monthly" as const,
      is_active: true,
    },
  ],
  bills_due_minor: 3000000,
  available_minor: 29308000,
};

const CARD_BILLS = [
  {
    id: "card:a-1:2026-12-05",
    name: "HDFC Regalia",
    amount_minor: 4419900,
    due_on: "2026-12-05",
    recurrence: "none" as const,
    is_active: true,
    kind: "card" as const,
    account_id: "a-1",
    state: "running" as const,
    closes_on: "2026-12-12",
    due_approx: true,
  },
  {
    id: "card:a-2:2026-11-20",
    name: "ICICI Amazon",
    amount_minor: 900000,
    due_on: "2026-11-20",
    recurrence: "none" as const,
    is_active: true,
    kind: "card" as const,
    account_id: "a-2",
    state: "paid" as const,
    paid_on: "2026-11-18",
  },
];

describe("Available", () => {
  it("is the first line of Today: Until payday → After salary", async () => {
    vi.mocked(fetchOverview).mockResolvedValue(
      overview({ after_salary: AFTER_SALARY }),
    );
    renderMoney();

    const line = await screen.findByTestId("money-available");
    expect(line).toHaveTextContent("Until payday 29 Nov");
    expect(line).toHaveTextContent("₹1,29,561");
    expect(line).toHaveTextContent("After salary");
    expect(line).toHaveTextContent("₹2,93,080");
    // First line of the Today section, right under its label.
    expect(line.previousElementSibling).toHaveTextContent("Today");
  });

  it("says it is waiting for the first payday when no salary is known", async () => {
    vi.mocked(fetchOverview).mockResolvedValue(
      overview({
        after_salary: {
          ...AFTER_SALARY,
          salary_minor: null,
          salary_seen_on: null,
          available_minor: null,
        },
      }),
    );
    renderMoney();
    const line = await screen.findByTestId("money-available");
    expect(line).toHaveTextContent("waiting for your first payday");
  });

  it("shows only Until payday on a payload without after_salary", async () => {
    renderMoney();
    const line = await screen.findByTestId("money-available");
    expect(line).toHaveTextContent("Until payday 29 Nov");
    expect(line).not.toHaveTextContent("After salary");
  });

  it("opens into one running sum with declared and card bills in one list", async () => {
    vi.mocked(fetchOverview).mockResolvedValue(
      overview({
        bills: [
          {
            id: "b-net",
            name: "Netflix",
            amount_minor: 64900,
            due_on: "2026-11-03",
            recurrence: "monthly",
            is_active: true,
          },
          ...CARD_BILLS,
        ],
        after_salary: AFTER_SALARY,
      }),
    );
    renderMoney();
    const line = await screen.findByTestId("money-available");
    expect(screen.queryByText("Money in bank")).not.toBeInTheDocument();

    fireEvent.click(within(line).getByRole("button", { expanded: false }));
    expect(screen.getByText("Money in bank")).toBeInTheDocument();
    expect(screen.queryByText("Card dues")).not.toBeInTheDocument();
    expect(screen.getByText("Bills due before payday")).toBeInTheDocument();
    expect(screen.getByText("Buffer")).toBeInTheDocument();
    expect(screen.getByText("Salary")).toBeInTheDocument();
    expect(line).toHaveTextContent("seen 27 Nov");
    expect(line).toHaveTextContent("Netflix · 3 Nov");
    expect(line).toHaveTextContent(
      "HDFC Regalia · so far · closes 12 Dec · due about 5 Dec",
    );
    expect(line).toHaveTextContent("ICICI Amazon · paid 18 Nov");
    expect(line).toHaveTextContent("Rent · 5 Dec");
    expect(screen.getByTestId("finance-after-salary")).toHaveTextContent(
      "₹2,93,080",
    );
  });

  it("says 'you told me' for a stated salary", async () => {
    vi.mocked(fetchOverview).mockResolvedValue(
      overview({ after_salary: { ...AFTER_SALARY, salary_stated: true } }),
    );
    renderMoney();
    const line = await screen.findByTestId("money-available");
    fireEvent.click(within(line).getByRole("button", { expanded: false }));
    expect(line).toHaveTextContent("you told me");
  });

  it("shows a salary that already landed without adding it again", async () => {
    vi.mocked(fetchOverview).mockResolvedValue(
      overview({
        after_salary: {
          ...AFTER_SALARY,
          salary_landed: true,
          salary_seen_on: "2026-12-26",
        },
      }),
    );
    renderMoney();
    const line = await screen.findByTestId("money-available");
    fireEvent.click(within(line).getByRole("button", { expanded: false }));
    expect(screen.getByTestId("finance-salary-landed")).toHaveTextContent(
      "landed 26 Dec · already in Money in bank",
    );
  });

  it("explains only the accounts Available is made of, with when each was stated", async () => {
    vi.mocked(fetchOverview).mockResolvedValue(
      overview({
        accounts: [
          account({ balance_as_of: "2026-11-03T06:00:00" }),
          account({
            id: "a-new",
            name: "HDFC ••1308",
            balance_minor: 0,
            balance_as_of: null,
          }),
          account({
            id: "a-pay",
            name: "Amazon Pay",
            kind: "wallet",
            balance_minor: 0,
          }),
          account({
            id: "a-card",
            name: "ICICI ••8003",
            kind: "credit_card",
            balance_minor: 4500000,
          }),
          account({
            id: "a-loan",
            name: "Bajaj Finserv",
            kind: "loan",
            balance_minor: 44500000,
          }),
        ],
      }),
    );
    renderMoney();
    const line = await screen.findByTestId("money-available");
    fireEvent.click(within(line).getByRole("button", { expanded: false }));
    fireEvent.click(screen.getByRole("button", { name: "Why this number" }));

    const why = screen.getByTestId("finance-why");
    expect(why).toHaveTextContent(
      "HDFC · money in bank ₹1,62,300 · as of 3 Nov",
    );
    expect(why).toHaveTextContent("HDFC ••1308 · money in bank not stated yet");
    expect(why).not.toHaveTextContent("Amazon Pay");
    expect(why).not.toHaveTextContent("Bajaj Finserv");
    // A card counts through its bills, never its balance.
    expect(why).not.toHaveTextContent("ICICI ••8003");
  });
});

describe("Where it went", () => {
  it("filters the feed by Head and by tag", async () => {
    renderMoney();
    const where = await screen.findByTestId("money-where");

    fireEvent.click(within(where).getByRole("button", { name: /Fuel/ }));
    await waitFor(() => expect(lastFeedFilters().head_id).toBe("h-fuel"));

    fireEvent.click(within(where).getByRole("button", { name: /Fuel/ }));
    // A second tap clears it (the unfiltered page is already cached).
    expect(within(where).getByRole("button", { name: /Fuel/ })).toHaveAttribute(
      "aria-pressed",
      "false",
    );
    expect(
      screen.queryByRole("button", { name: "Clear Fuel filter" }),
    ).not.toBeInTheDocument();

    fireEvent.click(
      within(where).getByRole("button", {
        name: /Vizag trip · 11–15 Nov · ₹12,000/,
      }),
    );
    await waitFor(() => expect(lastFeedFilters().tag).toBe("vizag-trip"));
  });

  it("filters to rows with no Head from the Not sorted yet bar", async () => {
    renderMoney();
    const where = await screen.findByTestId("money-where");
    fireEvent.click(
      within(where).getByRole("button", { name: /Not sorted yet/ }),
    );
    await waitFor(() => expect(lastFeedFilters().head_id).toBe("none"));
    expect(
      screen.getByRole("button", { name: "Clear Not sorted yet filter" }),
    ).toBeInTheDocument();
  });
});

describe("Trends follow the feed filter (#516)", () => {
  it("sits above the feed and starts unfiltered on six months", async () => {
    renderMoney();
    const chart = await screen.findByTestId("money-trends");
    expect(chart).toBeInTheDocument();
    expect(lastTrendsFilters()).toEqual({ months: 6 });
    // Where it went already lists the Heads: the chart does not repeat them.
    expect(within(chart).queryByText("Fuel")).not.toBeInTheDocument();
  });

  it("re-reads with the Head and the tag chosen in Where it went", async () => {
    renderMoney();
    const where = await screen.findByTestId("money-where");

    fireEvent.click(within(where).getByRole("button", { name: /Fuel/ }));
    await waitFor(() => expect(lastTrendsFilters().head_id).toBe("h-fuel"));
    // Never the month: that is the chart's x axis.
    expect(lastTrendsFilters()).not.toHaveProperty("month");

    fireEvent.click(within(where).getByRole("button", { name: /Vizag trip/ }));
    await waitFor(() => expect(lastTrendsFilters().tag).toBe("vizag-trip"));
  });

  it("passes the Spending type, and hides the chart for types that never count as spending", async () => {
    renderMoney();
    await screen.findByTestId("money-trends");

    fireEvent.click(screen.getByRole("button", { name: "Spending" }));
    await waitFor(() =>
      expect(lastTrendsFilters().direction).toEqual(["expense", "refund"]),
    );
    expect(screen.getByTestId("money-trends")).toBeInTheDocument();

    const callsBefore = vi.mocked(getTrends).mock.calls.length;
    fireEvent.click(screen.getByRole("button", { name: "Invested" }));
    await waitFor(() =>
      expect(screen.queryByTestId("money-trends")).not.toBeInTheDocument(),
    );
    expect(vi.mocked(getTrends).mock.calls.length).toBe(callsBefore);
  });

  it("re-reads twelve months from the 6/12 switch", async () => {
    renderMoney();
    const chart = await screen.findByTestId("money-trends");
    fireEvent.click(await within(chart).findByRole("button", { name: "12M" }));
    await waitFor(() => expect(lastTrendsFilters().months).toBe(12));
  });

  it("moves the month stepper from a bar and keeps the Head filter", async () => {
    renderMoney();
    const where = await screen.findByTestId("money-where");
    fireEvent.click(within(where).getByRole("button", { name: /Fuel/ }));
    await waitFor(() => expect(lastTrendsFilters().head_id).toBe("h-fuel"));

    const hits = await screen.findAllByTestId("finance-month-chart-hit");
    // Six bars, oldest first: the third is two months before this one.
    fireEvent.click(hits[3]);

    const target = shiftMonth(THIS_MONTH, -2);
    await waitFor(() =>
      expect(screen.getByTestId("money-month-label")).toHaveTextContent(
        formatMonthLong(target),
      ),
    );
    await waitFor(() => expect(lastFeedFilters().month).toBe(target));
    expect(lastFeedFilters().head_id).toBe("h-fuel");
    expect(
      within(screen.getByTestId("money-where")).getByRole("button", {
        name: /Fuel/,
      }),
    ).toHaveAttribute("aria-pressed", "true");
  });
});

describe("Feed", () => {
  it("groups rows by day with titles, account, place, Head and tags", async () => {
    renderMoney();

    const feed = await screen.findByTestId("money-feed");
    await findRow("t-fuel");
    expect(within(feed).getByText("Today")).toBeInTheDocument();
    expect(within(feed).getByText("Yesterday")).toBeInTheDocument();

    const fuel = screen.getByTestId("money-row-t-fuel");
    expect(fuel).toHaveTextContent("Fuel at Sri Sita Rama Fuels");
    expect(fuel).toHaveTextContent("HDFC ••2210");
    expect(fuel).toHaveTextContent("Visakhapatnam");
    expect(fuel).toHaveTextContent("Fuel");
    expect(fuel).toHaveTextContent("#car");
    expect(fuel).toHaveTextContent("−₹2,400");

    expect(screen.getByTestId("money-row-t-unnamed")).toHaveTextContent(
      "Unnamed",
    );

    const transfer = screen.getByTestId("money-row-t-transfer");
    expect(transfer).toHaveTextContent("→ ICICI ••7781");
    expect(transfer).toHaveTextContent("₹50,000");
    expect(transfer).not.toHaveTextContent("−₹50,000");

    const sip = screen.getByTestId("money-row-t-sip");
    expect(sip).toHaveTextContent("Invested");
    expect(sip).toHaveTextContent("₹10,000");
  });

  it("reads the current month by default and filters by type", async () => {
    renderMoney();
    await findRow("t-fuel");
    expect(lastFeedFilters()).toMatchObject({ month: THIS_MONTH, offset: 0 });

    fireEvent.click(screen.getByRole("button", { name: "Invested" }));
    await waitFor(() => expect(lastFeedFilters().direction).toBe("investment"));

    fireEvent.click(screen.getByRole("button", { name: "Spending" }));
    await waitFor(() =>
      expect(lastFeedFilters().direction).toEqual(["expense", "refund"]),
    );

    fireEvent.click(screen.getByRole("button", { name: "Moved" }));
    await waitFor(() => expect(lastFeedFilters().direction).toBe("transfer"));

    fireEvent.click(screen.getByRole("button", { name: "Family" }));
    await waitFor(() => expect(lastFeedFilters().direction).toBe("family"));

    fireEvent.click(screen.getByRole("button", { name: "Needs a look (1)" }));
    await waitFor(() => expect(lastFeedFilters().needs_review).toBe(true));
    expect(lastFeedFilters().direction).toBeUndefined();
  });

  it("pages the feed while pages come back full", async () => {
    const page = Array.from({ length: 50 }, (_, index) =>
      transaction({ id: `t-${index}`, title: `Row ${index}` }),
    );
    mockFeed(page);
    renderMoney();
    await findRow("t-0");

    fireEvent.click(screen.getByRole("button", { name: "Show more" }));
    await waitFor(() => expect(lastFeedFilters().offset).toBe(50));
  });

  it("opens a needs-a-look question in the Conversation, the one review surface", async () => {
    renderMoney();
    const row = await findRow("t-review");
    expect(row).toHaveTextContent("Is ₹80,000 to Rajesh K yours?");
    // The one-tap answers live in the Conversation's Pane, not on the row.
    expect(
      within(row).queryByRole("button", { name: "Yes, a transfer to me" }),
    ).toBeNull();

    fireEvent.click(
      within(row).getByRole("button", {
        name: "Answer: Is ₹80,000 to Rajesh K yours?",
      }),
    );

    await waitFor(() =>
      expect(startMoneyReview).toHaveBeenCalledWith("t-review"),
    );
    expect(revealConversation).toHaveBeenCalled();
    // Opening asks nothing of the ledger; the answer is the Pane's write.
    expect(updateTransaction).not.toHaveBeenCalled();
    // Tapping the question is not the drawer's tap.
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("says so when the question was answered elsewhere since the page loaded", async () => {
    startMoneyReview.mockRejectedValue({
      response: { status: 409, data: { error: "not_waiting" } },
    });
    renderMoney();
    const row = await findRow("t-review");
    const feedCalls = vi.mocked(listTransactions).mock.calls.length;

    fireEvent.click(
      within(row).getByRole("button", {
        name: "Answer: Is ₹80,000 to Rajesh K yours?",
      }),
    );

    expect(
      await screen.findByText("That one no longer needs a look."),
    ).toBeInTheDocument();
    expect(revealConversation).not.toHaveBeenCalled();
    await waitFor(() =>
      expect(vi.mocked(listTransactions).mock.calls.length).toBeGreaterThan(
        feedCalls,
      ),
    );
  });

  it("says a failed open didn't open, not that the row is answered", async () => {
    startMoneyReview.mockRejectedValue({
      response: { status: 500, data: { detail: "Internal server error" } },
    });
    renderMoney();
    const row = await findRow("t-review");

    fireEvent.click(
      within(row).getByRole("button", {
        name: "Answer: Is ₹80,000 to Rajesh K yours?",
      }),
    );

    expect(
      await screen.findByText("That question didn't open. Try again."),
    ).toBeInTheDocument();
    expect(screen.queryByText("That one no longer needs a look.")).toBeNull();
  });

  it("keeps the month and filter in history before opening the review", async () => {
    renderMoney();
    fireEvent.click(
      await screen.findByRole("button", { name: "Needs a look (1)" }),
    );
    const row = await findRow("t-review");

    fireEvent.click(
      within(row).getByRole("button", {
        name: "Answer: Is ₹80,000 to Rajesh K yours?",
      }),
    );

    await waitFor(() => expect(revealConversation).toHaveBeenCalled());
    await waitFor(() =>
      expect(screen.getByTestId("location")).toHaveTextContent(/^\/$/),
    );
    // Back lands on the same month and filter the owner left.
    fireEvent.click(screen.getByRole("button", { name: "Back" }));
    await waitFor(() =>
      expect(screen.getByTestId("location")).toHaveTextContent(
        `/money?month=${THIS_MONTH}&filter=review`,
      ),
    );
  });

  it("lists every waiting row, not one month's, and counts them all", async () => {
    vi.mocked(listTransactions).mockImplementation(async (filters = {}) =>
      isWaitingCount(filters)
        ? { transactions: [REVIEW], count: 1, total_count: 7, total_minor: 0 }
        : { transactions: [REVIEW], count: 1, total_minor: 0 },
    );
    renderMoney(["/money?filter=review"]);

    expect(
      await screen.findByRole("button", { name: "Needs a look (7)" }),
    ).toHaveAttribute("aria-pressed", "true");
    await waitFor(() => expect(lastFeedFilters().needs_review).toBe(true));
    expect(lastFeedFilters().month).toBeUndefined();
  });

  it("shows each row once when a new row shifts the next page", async () => {
    const page = Array.from({ length: 50 }, (_, index) =>
      transaction({ id: `t-${index}`, title: `Row ${index}` }),
    );
    vi.mocked(listTransactions).mockImplementation(async (filters = {}) => ({
      // The second read starts one row early: a new row landed meanwhile.
      transactions: filters.offset
        ? [page[49], transaction({ id: "t-50", title: "Row 50" })]
        : page,
      count: 50,
      total_minor: 0,
    }));
    renderMoney();
    await findRow("t-0");
    fireEvent.click(screen.getByRole("button", { name: "Show more" }));
    await findRow("t-50");
    expect(screen.getAllByTestId("money-row-t-49")).toHaveLength(1);
  });

  it("lets text give way so amounts never clip on a narrow screen", async () => {
    renderMoney();
    const row = await findRow("t-fuel");

    // The page grid's single mobile track can shrink below its content.
    expect(screen.getByTestId("money-columns").className).toContain(
      "grid-cols-1",
    );
    // The row's text column shrinks and the amount never does.
    const title = within(row).getByText("Fuel at Sri Sita Rama Fuels");
    expect(title.parentElement?.className).toContain("min-w-0");
    const amount = within(row).getByText("−₹2,400");
    expect(amount.className).toContain("shrink-0");

    const where = screen.getByTestId("money-where");
    const fuelAmount = within(where).getByText("₹2,400");
    expect(fuelAmount.className).toContain("shrink-0");
    expect(within(where).getByText("Fuel").className).toContain("min-w-0");
  });

  it("renders Where it went before the feed in the page's columns", async () => {
    renderMoney();
    await screen.findByTestId("money-where");
    const columns = screen.getByTestId("money-columns");
    const where = screen.getByTestId("money-where-column");
    expect(where.parentElement).toBe(columns);
    expect(columns.children[0]).toBe(where);
    expect(columns.children).toHaveLength(2);
    expect(
      within(columns.children[1] as HTMLElement).getByTestId("money-feed"),
    ).toBeTruthy();
  });

  it("mutes a transfer's title", async () => {
    renderMoney();
    const transfer = await findRow("t-transfer");
    const title = within(transfer).getByText("Moved to ICICI");
    expect(title.className).toContain("text-text-muted");
    expect(title.className).not.toContain("text-text-primary");
  });

  it("invites connecting Gmail when nothing has arrived yet", async () => {
    mockFeed([]);
    vi.mocked(fetchGmailConnection).mockResolvedValue(
      gmail({ status: "disconnected", last_synced_at: null }),
    );
    renderMoney();

    const empty = await screen.findByTestId("money-feed-empty");
    expect(empty).toHaveTextContent(/Connect Gmail/);
    fireEvent.click(
      within(empty).getByRole("button", { name: "Connect Gmail" }),
    );
    await waitFor(() => expect(getGmailConnectUrl).toHaveBeenCalled());
  });

  it("shows a quiet empty state when Gmail is connected but the month is empty", async () => {
    mockFeed([]);
    renderMoney();
    expect(await screen.findByTestId("money-feed-empty")).toHaveTextContent(
      "Nothing this month yet.",
    );
  });

  it("shows a feed error with a retry", async () => {
    vi.mocked(listTransactions).mockRejectedValue(new Error("boom"));
    renderMoney();
    const error = await screen.findByTestId("money-feed-error");
    vi.mocked(listTransactions).mockResolvedValue({
      transactions: [FUEL],
      count: 1,
      total_minor: 0,
    });
    fireEvent.click(within(error).getByRole("button", { name: "Try again" }));
    expect(await findRow("t-fuel")).toBeInTheDocument();
  });
});

describe("Transaction drawer", () => {
  async function openFuel() {
    renderMoney();
    const row = await findRow("t-fuel");
    fireEvent.click(within(row).getByRole("button", { name: /Fuel at Sri/ }));
    return screen.findByTestId("money-transaction-drawer");
  }

  it("shows the evidence behind the row", async () => {
    const drawer = await openFuel();
    expect(
      await within(drawer).findByText(
        "You've spent Rs 2,400 on your HDFC card",
      ),
    ).toBeInTheDocument();
    expect(drawer).toHaveTextContent("alerts@hdfcbank.net");
    expect(drawer).toHaveTextContent("Card alert");
    expect(listTransactionEvidence).toHaveBeenCalledWith("t-fuel");
  });

  it("links each Gmail evidence item to its exact email, and none without a url", async () => {
    const drawer = await openFuel();
    const links = await within(drawer).findAllByRole("link", {
      name: "Open in Gmail",
    });
    expect(links).toHaveLength(1);
    expect(links[0]).toHaveAttribute(
      "href",
      "https://mail.google.com/mail/?authuser=owner%40example.com#all/18c0ffee",
    );
    expect(links[0]).toHaveAttribute("target", "_blank");
    expect(links[0]).toHaveAttribute("rel", "noopener noreferrer");
  });

  it("says evidence isn't available when the read isn't shipped", async () => {
    vi.mocked(listTransactionEvidence).mockResolvedValue(null);
    const drawer = await openFuel();
    expect(
      await within(drawer).findByText("Evidence isn't available yet."),
    ).toBeInTheDocument();
  });

  it("saves an edited title, type and tags with undo", async () => {
    const drawer = await openFuel();

    fireEvent.change(within(drawer).getByLabelText("Title"), {
      target: { value: "Fuel for the Vizag trip" },
    });
    fireEvent.change(within(drawer).getByLabelText("Tags"), {
      target: { value: "car, Vizag Trip" },
    });
    fireEvent.click(within(drawer).getByRole("radio", { name: "Refund" }));
    fireEvent.click(within(drawer).getByRole("button", { name: "Save" }));

    await waitFor(() =>
      expect(updateTransaction).toHaveBeenCalledWith(
        "t-fuel",
        expect.objectContaining({
          title: "Fuel for the Vizag trip",
          tags: ["car", "vizag-trip"],
          direction: "refund",
          my_share_minor: 240000,
        }),
      ),
    );
    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
    await waitFor(() =>
      expect(updateTransaction).toHaveBeenLastCalledWith(
        "t-fuel",
        expect.objectContaining({
          title: "Fuel at Sri Sita Rama Fuels",
          tags: ["car"],
          direction: "expense",
        }),
      ),
    );
  });

  it("marks a row as Family from the type picker, keeping its side", async () => {
    const drawer = await openFuel();
    fireEvent.click(within(drawer).getByRole("radio", { name: "Family" }));
    fireEvent.click(within(drawer).getByRole("button", { name: "Save" }));

    await waitFor(() =>
      expect(updateTransaction).toHaveBeenCalledWith(
        "t-fuel",
        expect.objectContaining({ direction: "family", flow: "out" }),
      ),
    );
  });

  it("applies the change to this payee when asked", async () => {
    const drawer = await openFuel();
    fireEvent.change(within(drawer).getByLabelText("Head"), {
      target: { value: "h-dining" },
    });
    fireEvent.click(
      within(drawer).getByRole("switch", {
        name: "Always for Sri Sita Rama Fuels",
      }),
    );
    fireEvent.click(within(drawer).getByRole("button", { name: "Save" }));

    await waitFor(() =>
      expect(applyPayeeRule).toHaveBeenCalledWith("t-fuel", ["head_id"]),
    );
    expect(
      await screen.findByText(/applied to 4 more from Sri Sita Rama Fuels/i),
    ).toBeInTheDocument();

    // One Undo reverts the rule's re-application and the row's own edit.
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(undoPayeeRule).toHaveBeenCalledWith("u-1"));
    await waitFor(() =>
      expect(updateTransaction).toHaveBeenLastCalledWith(
        "t-fuel",
        expect.objectContaining({ head_id: "h-fuel", direction: "expense" }),
      ),
    );
  });

  it("says so quietly when the rule's undo has expired, and still reverts the row", async () => {
    vi.mocked(undoPayeeRule).mockResolvedValue(false);
    const drawer = await openFuel();
    fireEvent.change(within(drawer).getByLabelText("Head"), {
      target: { value: "h-dining" },
    });
    fireEvent.click(
      within(drawer).getByRole("switch", {
        name: "Always for Sri Sita Rama Fuels",
      }),
    );
    fireEvent.click(within(drawer).getByRole("button", { name: "Save" }));
    await screen.findByText(/applied to 4 more from Sri Sita Rama Fuels/i);

    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(
      await screen.findByText(/can no longer be undone/i),
    ).toBeInTheDocument();
    await waitFor(() =>
      expect(updateTransaction).toHaveBeenLastCalledWith(
        "t-fuel",
        expect.objectContaining({ head_id: "h-fuel" }),
      ),
    );
  });

  it("keeps the drawer open when a refetch drops its row from the feed", async () => {
    const drawer = await openFuel();
    fireEvent.change(within(drawer).getByLabelText("Title"), {
      target: { value: "Half-typed" },
    });
    mockFeed([UNNAMED]);
    await act(() => queryClient.invalidateQueries());
    await findRow("t-unnamed");
    await waitFor(() =>
      expect(screen.queryByTestId("money-row-t-fuel")).not.toBeInTheDocument(),
    );
    expect(screen.getByTestId("money-transaction-drawer")).toBeInTheDocument();
    expect(screen.getByLabelText("Title")).toHaveValue("Half-typed");
  });

  it("shows a normal error and keeps the toggle when the rule request 404s", async () => {
    vi.mocked(applyPayeeRule).mockRejectedValue(new Error("not found"));
    const drawer = await openFuel();
    fireEvent.click(
      within(drawer).getByRole("switch", {
        name: "Always for Sri Sita Rama Fuels",
      }),
    );
    fireEvent.click(within(drawer).getByRole("button", { name: "Save" }));

    expect(
      await screen.findByText(/the rule for Sri Sita Rama Fuels didn't save/i),
    ).toBeInTheDocument();
    const row = await findRow("t-fuel");
    fireEvent.click(within(row).getByRole("button", { name: /Fuel at Sri/ }));
    const reopened = await screen.findByTestId("money-transaction-drawer");
    expect(
      within(reopened).getByRole("switch", { name: /Always for/ }),
    ).toBeInTheDocument();
  });

  it("does not restore the row when the rule's undo fails", async () => {
    vi.mocked(undoPayeeRule).mockRejectedValue(new Error("boom"));
    const drawer = await openFuel();
    fireEvent.change(within(drawer).getByLabelText("Head"), {
      target: { value: "h-dining" },
    });
    fireEvent.click(
      within(drawer).getByRole("switch", {
        name: "Always for Sri Sita Rama Fuels",
      }),
    );
    fireEvent.click(within(drawer).getByRole("button", { name: "Save" }));
    await screen.findByText(/applied to 4 more from Sri Sita Rama Fuels/i);
    vi.mocked(updateTransaction).mockClear();

    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(
      await screen.findByText("Undo didn't go through."),
    ).toBeInTheDocument();
    expect(updateTransaction).not.toHaveBeenCalled();
  });

  it("deletes with undo", async () => {
    const drawer = await openFuel();
    fireEvent.click(within(drawer).getByRole("button", { name: "Delete" }));

    await waitFor(() =>
      expect(deleteTransaction).toHaveBeenCalledWith("t-fuel"),
    );
    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
    await waitFor(() =>
      expect(restoreTransaction).toHaveBeenCalledWith("t-fuel"),
    );
  });
});

describe("Family rows", () => {
  it("reads which way family money went, in its own tone", async () => {
    mockFeed([
      transaction({
        id: "t-amma",
        title: "IMPS to Amma",
        direction: "family",
        flow: "out",
        amount_minor: 1000000,
        my_share_minor: 1000000,
      }),
      transaction({
        id: "t-anna",
        title: "IMPS from Anna",
        direction: "family",
        flow: "in",
        amount_minor: 300000,
        my_share_minor: 300000,
      }),
    ]);
    renderMoney();
    const sent = await findRow("t-amma");
    expect(sent).toHaveTextContent("To family");
    expect(sent).toHaveTextContent("₹10,000");
    expect(sent).not.toHaveTextContent("+₹10,000");
    const received = await findRow("t-anna");
    expect(received).toHaveTextContent("From family");
    expect(received).toHaveTextContent("+₹3,000");
  });

  it("adds money received from family by picking Income, then Family", async () => {
    renderMoney();
    await findRow("t-fuel");
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("radio", { name: "Income" }));
    fireEvent.click(within(dialog).getByRole("radio", { name: "Family" }));
    fireEvent.change(within(dialog).getByLabelText("Amount"), {
      target: { value: "2000" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "Add" }));
    await waitFor(() =>
      expect(createTransaction).toHaveBeenCalledWith(
        expect.objectContaining({ direction: "family", flow: "in" }),
      ),
    );
  });
});

describe("Add", () => {
  it("adds an investment with a title, tags and a place", async () => {
    renderMoney();
    await findRow("t-fuel");
    fireEvent.click(screen.getByRole("button", { name: "Add" }));

    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("radio", { name: "Investment" }));
    fireEvent.change(within(dialog).getByLabelText("Amount"), {
      target: { value: "5000" },
    });
    fireEvent.change(within(dialog).getByLabelText("Title (optional)"), {
      target: { value: "Gold ETF" },
    });
    fireEvent.change(within(dialog).getByLabelText("Tags (optional)"), {
      target: { value: "gold" },
    });
    fireEvent.change(within(dialog).getByLabelText("Place (optional)"), {
      target: { value: "Hyderabad" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "Add" }));

    await waitFor(() =>
      expect(createTransaction).toHaveBeenCalledWith(
        expect.objectContaining({
          amount_minor: 500000,
          direction: "investment",
          title: "Gold ETF",
          tags: ["gold"],
          place: "Hyderabad",
        }),
      ),
    );
    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
    await waitFor(() =>
      expect(deleteTransaction).toHaveBeenCalledWith("t-new"),
    );
  });
});

describe("Settings drawer", () => {
  async function openSettings() {
    renderMoney();
    await findRow("t-fuel");
    fireEvent.click(screen.getByRole("button", { name: "Money settings" }));
    return screen.findByTestId("money-settings-drawer");
  }

  it("holds Gmail, accounts, Bills, payday and payee rules", async () => {
    const drawer = await openSettings();
    expect(await within(drawer).findByText("owner@example.com")).toBeVisible();
    expect(within(drawer).getByText("Netflix")).toBeInTheDocument();
    expect(within(drawer).getByLabelText("Payday day")).toHaveValue("29");
    expect(
      await within(drawer).findByText("Sri Sita Rama Fuels"),
    ).toBeInTheDocument();
  });

  it("gives an account's name its own line in the drawer", async () => {
    vi.mocked(listAccounts).mockResolvedValue([
      account({ name: "ICICI Amazon Pay card ••947", last4: "0947" }),
    ]);
    const drawer = await openSettings();
    const accounts = await within(drawer).findByTestId("finance-accounts");
    const name = within(accounts).getByText("ICICI Amazon Pay card ••947");
    // Wraps rather than truncating, and shares its line with nothing else.
    expect(name.className).not.toContain("truncate");
    expect(name.className).toContain("break-words");
    expect(name.parentElement?.children).toHaveLength(1);
    // The last four isn't repeated when the name already carries it.
    expect(accounts).not.toHaveTextContent("••947 ••0947");
  });

  it("confirms a discovered account", async () => {
    const drawer = await openSettings();
    fireEvent.click(
      await within(drawer).findByRole("button", { name: "Confirm ICICI" }),
    );
    await waitFor(() =>
      expect(updateAccount).toHaveBeenCalledWith("a-icici", {
        discovered: false,
      }),
    );

    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
    await waitFor(() =>
      expect(updateAccount).toHaveBeenLastCalledWith(
        "a-icici",
        expect.objectContaining({
          name: "ICICI",
          institution: "ICICI Bank",
          discovered: true,
          is_archived: false,
        }),
      ),
    );
  });

  it("deletes a payee rule with undo", async () => {
    const drawer = await openSettings();
    fireEvent.click(
      await within(drawer).findByRole("button", {
        name: "Delete rule for Sri Sita Rama Fuels",
      }),
    );
    await waitFor(() => expect(deleteRule).toHaveBeenCalledWith("r-1"));
    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
    await waitFor(() =>
      expect(createRule).toHaveBeenCalledWith(
        expect.objectContaining({
          match_key: "sri sita rama fuels",
          head_id: "h-fuel",
        }),
      ),
    );
  });

  it("disconnects Gmail after a confirm", async () => {
    const drawer = await openSettings();
    fireEvent.click(
      await within(drawer).findByRole("button", { name: "Disconnect" }),
    );
    const confirm = await screen.findByRole("dialog", {
      name: "Disconnect Gmail?",
    });
    fireEvent.click(
      within(confirm).getByRole("button", { name: "Disconnect" }),
    );
    await waitFor(() => expect(disconnectGmail).toHaveBeenCalled());
  });

  it("saves a home city override", async () => {
    const drawer = await openSettings();
    fireEvent.change(await within(drawer).findByLabelText("Home city"), {
      target: { value: "Vizag" },
    });
    fireEvent.click(
      within(drawer).getByRole("button", { name: /save settings/i }),
    );
    await waitFor(() =>
      expect(updateSettings).toHaveBeenCalledWith(
        expect.objectContaining({ home_city: "Vizag" }),
      ),
    );
  });

  it("saves payday and buffer", async () => {
    const drawer = await openSettings();
    fireEvent.change(await within(drawer).findByLabelText("Payday day"), {
      target: { value: "1" },
    });
    fireEvent.click(
      within(drawer).getByRole("button", { name: "Save settings" }),
    );
    await waitFor(() =>
      expect(updateSettings).toHaveBeenCalledWith({
        payday_day: 1,
        buffer_minor: 1000000,
      }),
    );
  });

  it("hides sections whose endpoints aren't shipped", async () => {
    vi.mocked(listRules).mockResolvedValue(null);
    vi.mocked(fetchGmailConnection).mockResolvedValue(null);
    const drawer = await openSettings();
    expect(
      await within(drawer).findByText("Gmail connection isn't available yet."),
    ).toBeInTheDocument();
    expect(within(drawer).queryByText("Payee rules")).not.toBeInTheDocument();
  });
});

const HOLDINGS: FinanceHoldings = {
  as_of: "2026-10-31",
  total_value_minor: 72783375,
  sources: [{ kind: "nsdl", as_of: "2026-10-31" }],
  holdings: [
    {
      id: "hd-1",
      name: "RELIANCE INDUSTRIES LIMITED",
      isin: "INE002A01018",
      kind: "equity",
      units: "25",
      value_minor: 7126250,
      as_of: "2026-10-31",
      source_kind: "nsdl",
    },
    {
      id: "hd-2",
      name: "HDFC FLEXI CAP FUND - DIRECT PLAN - GROWTH",
      isin: "INF179K01VC4",
      kind: "mutual_fund",
      units: "102.702",
      value_minor: 19002278,
      as_of: "2026-10-31",
      source_kind: "nsdl",
    },
  ],
};

describe("Holdings (#359)", () => {
  it("shows the holdings line in Today and opens the list", async () => {
    vi.mocked(fetchHoldings).mockResolvedValue(HOLDINGS);
    renderMoney();
    const line = await screen.findByTestId("money-holdings-line");
    expect(line).toHaveTextContent("Holdings · ₹7,27,833.75 · as of 31 Oct");
    expect(
      within(screen.getByTestId("money-today")).getByTestId(
        "money-holdings-line",
      ),
    ).toBe(line);
    // The Invested tile is this month's money and carries no holdings button.
    const invested = screen.getByTestId("money-invested");
    expect(invested).toHaveTextContent("₹10,000");
    expect(within(invested).queryByRole("button")).not.toBeInTheDocument();

    fireEvent.click(line);
    const drawer = await screen.findByTestId("money-holdings-drawer");
    expect(
      within(drawer).getByTestId("money-holdings-total"),
    ).toHaveTextContent("₹7,27,833.75");
    expect(drawer).toHaveTextContent("NSDL 31 Oct 2026");
    const shares = within(drawer).getByTestId("holdings-equity");
    expect(shares).toHaveTextContent("Shares");
    expect(shares).toHaveTextContent("RELIANCE INDUSTRIES LIMITED");
    expect(shares).toHaveTextContent("25 units");
    const funds = within(drawer).getByTestId("holdings-mutual_fund");
    expect(funds).toHaveTextContent("102.702 units");
    expect(funds).toHaveTextContent("₹1,90,022.78");
  });

  it("leaves the holdings line out before a statement was read", async () => {
    renderMoney();
    await screen.findByTestId("money-invested");
    expect(screen.queryByTestId("money-holdings-line")).not.toBeInTheDocument();
  });
});

const LOANS: FinanceLoans = {
  total_outstanding_minor: 98_000_000,
  loans: [
    {
      account_id: "acc-loan",
      name: "Bajaj loan against securities",
      institution: "Bajaj Finserv",
      account_ref: "234760",
      sanction_minor: 150_000_000,
      outstanding_minor: 98_000_000,
      outstanding_interest_minor: null,
      outstanding_charges_minor: null,
      drawing_power_minor: 120_000_000,
      available_for_disbursement_minor: 22_000_000,
      shortfall_minor: null,
      dp_to_loan_percent: "122.45",
      pledged_value_minor: 240_000_000,
      as_of: "2026-11-15",
      low_coverage: false,
      note: null,
    },
  ],
};

const WALLETS: FinanceWallets = {
  wallets: [
    {
      account_id: "w1",
      name: "Amazon Pay",
      institution: null,
      last4: null,
      balance_minor: null,
      balance_as_of: null,
      spent_this_month_minor: 48_831,
      discovered: false,
    },
    {
      account_id: "w2",
      name: "FASTag",
      institution: null,
      last4: "4821",
      balance_minor: 120_000,
      balance_as_of: null,
      spent_this_month_minor: 0,
      discovered: false,
    },
  ],
  total_balance_minor: 120_000,
  spent_this_month_minor: 48_831,
};

describe("Today section (#568)", () => {
  it("holds Available, a loan line, wallet lines and holdings, with no Loan or Wallets card", async () => {
    vi.mocked(fetchLoans).mockResolvedValue(LOANS);
    vi.mocked(fetchWallets).mockResolvedValue(WALLETS);
    vi.mocked(fetchHoldings).mockResolvedValue(HOLDINGS);
    renderMoney();
    const today = await screen.findByTestId("money-today");
    const inToday = within(today);
    expect(today).toHaveTextContent("Today");
    expect(await inToday.findByTestId("money-available")).toBeInTheDocument();
    expect(
      await inToday.findByTestId("money-loan-line-acc-loan"),
    ).toHaveTextContent("Loan · Bajaj Finserv");
    expect(await inToday.findByTestId("money-wallet-w1")).toHaveTextContent(
      "Amazon Pay",
    );
    expect(inToday.getByTestId("money-wallet-w2")).toHaveTextContent(
      "FASTag ••4821",
    );
    expect(inToday.getByTestId("money-holdings-line")).toBeInTheDocument();
    expect(today).toHaveTextContent("Not part of Available");
    expect(today).not.toHaveTextContent("spent this month");
    expect(screen.queryByText("Loan")).not.toBeInTheDocument();
    expect(screen.queryByText("Wallets")).not.toBeInTheDocument();
  });

  it("stepping to a past month changes only the month section", async () => {
    vi.mocked(fetchLoans).mockResolvedValue(LOANS);
    renderMoney();
    const today = await screen.findByTestId("money-today");
    const section = screen.getByTestId("money-month-section");
    expect(
      within(section).getByTestId("money-month-label"),
    ).toBeInTheDocument();
    expect(within(today).queryByTestId("money-month-label")).toBeNull();
    expect(
      within(today).queryByRole("button", { name: "Previous month" }),
    ).toBeNull();
    await within(today).findByTestId("money-loan-line-acc-loan");
    const before = today.textContent;

    fireEvent.click(
      within(section).getByRole("button", { name: "Previous month" }),
    );
    const previous = shiftMonth(THIS_MONTH, -1);
    await waitFor(() => expect(fetchMonth).toHaveBeenCalledWith(previous));
    expect(screen.getByTestId("money-today").textContent).toBe(before);
    expect(fetchOverview).toHaveBeenCalledTimes(1);
  });

  it("puts the month stepper out of the header", async () => {
    renderMoney();
    await screen.findByTestId("money-today");
    const header = screen
      .getByRole("heading", { name: "Money" })
      .closest("header");
    expect(header).not.toBeNull();
    expect(
      within(header as HTMLElement).queryByRole("button", {
        name: "Previous month",
      }),
    ).toBeNull();
  });

  it("shows a healthy loan with lender, owed and cover", async () => {
    vi.mocked(fetchLoans).mockResolvedValue(LOANS);
    renderMoney();
    const line = await screen.findByTestId("money-loan-line-acc-loan");
    expect(line).toHaveTextContent("Loan · Bajaj Finserv");
    expect(line).toHaveTextContent("₹9,80,000 owed");
    expect(line).toHaveTextContent("cover 122.45%");
    expect(screen.queryByTestId("loan-shortfall")).not.toBeInTheDocument();
  });

  it("shows a short loan as short by on its line, with no tap", async () => {
    vi.mocked(fetchLoans).mockResolvedValue({
      ...LOANS,
      loans: [
        { ...LOANS.loans[0], low_coverage: true, shortfall_minor: 5_000_000 },
      ],
    });
    renderMoney();
    expect(await screen.findByTestId("loan-shortfall")).toHaveTextContent(
      "short by ₹50,000",
    );
  });

  it("opens a loan's other figures in place when its line is tapped", async () => {
    vi.mocked(fetchLoans).mockResolvedValue(LOANS);
    renderMoney();
    const line = await screen.findByTestId("money-loan-line-acc-loan");
    expect(screen.queryByTestId("loan-can-draw")).not.toBeInTheDocument();
    fireEvent.click(within(line).getAllByRole("button")[0]);
    expect(screen.getByTestId("loan-can-draw")).toHaveTextContent("₹2,20,000");
    expect(screen.getByTestId("loan-collateral")).toHaveTextContent(
      "₹24,00,000",
    );
    expect(screen.getByTestId("loan-cover")).toHaveTextContent("122.45%");
    expect(line).toHaveTextContent("as of 15 Nov");
  });

  it("opens the balance dialog from a wallet's Set balance", async () => {
    vi.mocked(fetchWallets).mockResolvedValue(WALLETS);
    renderMoney();
    fireEvent.click(
      await screen.findByRole("button", { name: "Set balance for Amazon Pay" }),
    );
    expect(
      await screen.findByRole("dialog", { name: "Amazon Pay balance" }),
    ).toBeInTheDocument();
  });

  it("leaves out lines with no data, keeping Available", async () => {
    renderMoney();
    const today = await screen.findByTestId("money-today");
    await within(today).findByTestId("money-available");
    expect(within(today).queryByTestId("money-holdings-line")).toBeNull();
    expect(today).not.toHaveTextContent("Loan ·");
    expect(today).not.toHaveTextContent("Not part of Available");
  });

  it("shows the Available retry inside Today when it fails to load", async () => {
    vi.mocked(fetchOverview).mockRejectedValue(new Error("boom"));
    vi.mocked(fetchWallets).mockResolvedValue(WALLETS);
    renderMoney();
    const today = await screen.findByTestId("money-today");
    expect(
      await within(today).findByTestId("finance-available-error"),
    ).toHaveTextContent("Available didn't load.");
  });

  it("shows no Today section when nothing today has data", async () => {
    vi.mocked(fetchOverview).mockResolvedValue({
      ...overview(),
      window: undefined,
      components: undefined,
    } as never);
    renderMoney();
    await screen.findByTestId("money-invested");
    expect(screen.queryByTestId("money-today")).not.toBeInTheDocument();
  });
});

describe("Assistant Panes", () => {
  it("renders the finance.overview payload in the Pane form", () => {
    const payload = overview() as FinanceOverviewPayload;
    render(<FinanceOverviewView payload={payload} />);
    expect(screen.getByTestId("finance-overview-card")).toHaveTextContent(
      "₹1,29,561",
    );
  });

  it("registers the finance.overview and finance.trends View Components", () => {
    expect(getViewComponent("finance.overview")).toBeTruthy();
    expect(getViewComponent("finance.trends")).toBeTruthy();
  });
});

describe("Money: reading progress and account questions (#354)", () => {
  const ACCOUNT_ROW = transaction({
    id: "t-acct",
    status: "needs_review",
    title: "Spent at Swiggy",
    review_question: "Is HDFC Bank ••2210 yours?",
    review_options: [{ label: "Yes, mine", patch: { account_answer: "mine" } }],
  });

  async function openDrawer() {
    fireEvent.click(
      await screen.findByRole("button", { name: "Money settings" }),
    );
    return screen.findByTestId("money-settings-drawer");
  }

  it("shows Indian-grouped reading progress while mail is unread", async () => {
    vi.mocked(fetchGmailConnection).mockResolvedValue(
      gmail({ extraction: { processed: 1200, pending: 118_800 } }),
    );
    renderMoney();
    expect(await screen.findByTestId("money-gmail-status")).toHaveTextContent(
      "Reading 1,200 of 1,20,000",
    );
  });

  it("shows reading progress while the backfill runs, then goes back to synced", async () => {
    vi.mocked(fetchGmailConnection).mockResolvedValue(
      gmail({
        backfill: { state: "running", imported: 5, window_start: null },
        extraction: { processed: 40, pending: 0 },
      }),
    );
    renderMoney();
    expect(await screen.findByTestId("money-gmail-status")).toHaveTextContent(
      "Reading 40 of 40",
    );
    cleanup();

    vi.mocked(fetchGmailConnection).mockResolvedValue(
      gmail({ extraction: { processed: 40, pending: 0 } }),
    );
    renderMoney();
    expect(await screen.findByTestId("money-gmail-status")).toHaveTextContent(
      "Gmail synced 4m ago",
    );
  });

  it("copes with a backend that sends no extraction field", async () => {
    renderMoney();
    expect(await screen.findByTestId("money-gmail-status")).toHaveTextContent(
      "Gmail synced 4m ago",
    );
    cleanup();
    vi.mocked(fetchGmailConnection).mockResolvedValue(
      gmail({
        backfill: { state: "running", imported: 7, window_start: null },
      }),
    );
    renderMoney();
    expect(await screen.findByTestId("money-gmail-status")).toHaveTextContent(
      "Importing from Gmail · 7 so far",
    );
  });

  it("shows reading progress in the settings drawer too", async () => {
    vi.mocked(fetchGmailConnection).mockResolvedValue(
      gmail({ extraction: { processed: 10, pending: 90 } }),
    );
    renderMoney();
    const drawer = await openDrawer();
    expect(await within(drawer).findByTestId("money-gmail")).toHaveTextContent(
      "Reading 10 of 100",
    );
  });

  it("opens an account question in the Conversation from any waiting row", async () => {
    const sibling = transaction({
      ...ACCOUNT_ROW,
      id: "t-acct-2",
      title: "Fuel at Sri Sita Rama Fuels",
    });
    mockFeed([ACCOUNT_ROW, sibling]);
    renderMoney();
    const row = await findRow("t-acct-2");
    // "Yes, mine" / "Not mine" are the Pane's answers, not the row's.
    expect(within(row).queryByRole("button", { name: "Yes, mine" })).toBeNull();

    fireEvent.click(
      within(row).getByRole("button", {
        name: "Answer: Is HDFC Bank ••2210 yours?",
      }),
    );

    await waitFor(() =>
      expect(startMoneyReview).toHaveBeenCalledWith("t-acct-2"),
    );
    expect(updateTransaction).not.toHaveBeenCalled();
  });

  it("restores an account that was answered 'Not mine' from settings", async () => {
    vi.mocked(listAccounts).mockImplementation(async (includeArchived) =>
      includeArchived
        ? [
            ...ACCOUNTS,
            account({ id: "a-gone", name: "HDFC ••2210", is_archived: true }),
          ]
        : ACCOUNTS,
    );
    renderMoney();

    const drawer = await openDrawer();
    fireEvent.click(
      await within(drawer).findByRole("button", { name: "Archive ICICI" }),
    );
    await waitFor(() =>
      expect(updateAccount).toHaveBeenCalledWith("a-icici", {
        is_archived: true,
      }),
    );
    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
    await waitFor(() =>
      expect(updateAccount).toHaveBeenLastCalledWith(
        "a-icici",
        expect.objectContaining({ is_archived: false }),
      ),
    );

    fireEvent.click(
      await within(drawer).findByRole("button", {
        name: "Restore HDFC ••2210",
      }),
    );
    await waitFor(() =>
      expect(updateAccount).toHaveBeenCalledWith("a-gone", {
        is_archived: false,
      }),
    );
  });
});

describe("Statement details moved to What Jarvis knows (#543)", () => {
  it("shows no statement identity or CAS password card in Money settings", async () => {
    renderMoney();
    await findRow("t-fuel");
    fireEvent.click(screen.getByRole("button", { name: "Money settings" }));
    const drawer = await screen.findByTestId("money-settings-drawer");
    await within(drawer).findByLabelText("Payday day");
    expect(within(drawer).queryByTestId("money-statements")).toBeNull();
    expect(within(drawer).queryByTestId("money-statement-identity")).toBeNull();
    expect(within(drawer).queryByTestId("money-cas")).toBeNull();
  });

  it("no longer opens the settings drawer from ?settings=statements", async () => {
    renderMoney(["/money?settings=statements"]);
    await findRow("t-fuel");
    expect(screen.queryByTestId("money-settings-drawer")).toBeNull();
  });
});

describe("Money: tell Jarvis instead of selecting", () => {
  const OCCASION = {
    day: "2026-12-12",
    count: 5,
    total_minor: 500000,
    question: "5 payments on Sat 12 Dec evening, one occasion?",
    reference: "5 payments · Sat 12 Dec evening",
  };

  it("has no select circle, checkbox, Select all or bulk bar", async () => {
    renderMoney();
    await findRow("t-fuel");

    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /select/i }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("toolbar", { name: /bulk/i }),
    ).not.toBeInTheDocument();
  });

  it("asks the grouped question and Name it puts the reference in the Jarvis box", async () => {
    vi.mocked(listOccasions).mockResolvedValue([OCCASION]);
    const seeded = vi.fn();
    window.addEventListener("jarvis:rail-draft", (event) =>
      seeded((event as CustomEvent<string>).detail),
    );
    renderMoney();

    expect(
      await screen.findByText(
        "5 payments on Sat 12 Dec evening, one occasion?",
      ),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Name it" }));

    expect(seeded).toHaveBeenCalledWith("5 payments · Sat 12 Dec evening");
    expect(revealConversation).toHaveBeenCalled();
  });

  it("Not together hides the card with an Undo toast that brings it back", async () => {
    vi.mocked(listOccasions).mockResolvedValue([OCCASION]);
    vi.mocked(dismissOccasion).mockResolvedValue(undefined);
    vi.mocked(restoreOccasion).mockResolvedValue(undefined);
    renderMoney();

    fireEvent.click(
      await screen.findByRole("button", { name: "Not together" }),
    );
    vi.mocked(listOccasions).mockResolvedValue([]);

    await waitFor(() =>
      expect(dismissOccasion).toHaveBeenCalledWith("2026-12-12"),
    );
    await waitFor(() =>
      expect(
        screen.queryByTestId("money-occasion-card"),
      ).not.toBeInTheDocument(),
    );
    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
    await waitFor(() =>
      expect(restoreOccasion).toHaveBeenCalledWith("2026-12-12"),
    );
  });

  it("marks rows Jarvis tagged as Tagged just now until reload", async () => {
    renderMoney();
    await findRow("t-fuel");
    expect(screen.queryByText("Tagged just now")).not.toBeInTheDocument();

    // Jarvis tags the row in the rail; the finance effect refetches the feed.
    mockFeed(
      FEED_ROWS.map((row) =>
        row.id === "t-fuel" ? { ...row, tags: ["party"] } : row,
      ),
    );
    await act(async () => {
      await queryClient.invalidateQueries({ queryKey: ["finance"] });
    });

    expect(await screen.findByText("Tagged just now")).toBeInTheDocument();
    expect(screen.getAllByText("Tagged just now")).toHaveLength(1);
  });
});
