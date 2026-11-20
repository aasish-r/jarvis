import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../../api/finance");
vi.mock("../../api/memories");

import { listTransactionEvidence } from "../../api/finance";
import { forgetMemory, restoreMemory } from "../../api/memories";
import { TransactionDrawer } from "../../components/finance/TransactionDrawer";
import { ToastProvider } from "../../ui";
import type { FinanceTransaction } from "../../types/finance";

const REMEMBERED = {
  id: "m-1",
  text: "Willing to pay ~2× usual for special-occasion clothing",
};

function transaction(
  overrides: Partial<FinanceTransaction> = {},
): FinanceTransaction {
  return {
    id: "t-1",
    occurred_on: "2026-11-01",
    amount_minor: 400000,
    my_share_minor: 400000,
    currency: "INR",
    direction: "expense",
    one_off: false,
    cashback: false,
    head_id: "h-1",
    head_name: "Shopping",
    account_id: null,
    account_name: null,
    merchant: "Fabindia",
    note: "happy paying 4k vs usual 2k for special-occasion clothes",
    task_id: null,
    source: "manual",
    status: "posted",
    title: "Kurta",
    tags: [],
    counterparty: null,
    counter_account_id: null,
    place: null,
    review_question: null,
    review_options: [],
    user_edited: true,
    evidence_count: 0,
    remembered: REMEMBERED,
    created_at: "2026-11-01T09:00:00Z",
    updated_at: "2026-11-01T09:00:00Z",
    ...overrides,
  };
}

function renderDrawer(
  row: FinanceTransaction,
  onSave: (...args: unknown[]) => Promise<FinanceTransaction | void> = vi.fn(
    async () => undefined,
  ),
) {
  const onClose = vi.fn();
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <TransactionDrawer
          transaction={row}
          heads={[
            {
              id: "h-1",
              name: "Shopping",
              sort_order: 0,
              is_archived: false,
              created_at: "",
              updated_at: "",
            },
          ]}
          accounts={[]}
          onClose={onClose}
          onSave={onSave as never}
          onDelete={vi.fn()}
        />
      </ToastProvider>
    </QueryClientProvider>,
  );
  return { onClose, onSave };
}

describe("Transaction drawer comment", () => {
  beforeEach(() => {
    vi.mocked(listTransactionEvidence).mockResolvedValue([]);
    vi.mocked(forgetMemory).mockResolvedValue(undefined);
    vi.mocked(restoreMemory).mockResolvedValue({} as never);
  });
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it("offers the Note as a multi-line Comment and saves its line breaks", async () => {
    const { onSave } = renderDrawer(transaction({ remembered: null }));
    const drawer = screen.getByTestId("money-transaction-drawer");

    const comment = within(drawer).getByLabelText("Comment");
    expect(comment.tagName).toBe("TEXTAREA");
    fireEvent.change(comment, { target: { value: "first line\nsecond line" } });
    fireEvent.click(within(drawer).getByRole("button", { name: "Save" }));

    await waitFor(() =>
      expect(onSave).toHaveBeenCalledWith(
        expect.anything(),
        expect.objectContaining({ note: "first line\nsecond line" }),
        false,
      ),
    );
  });

  it("shows the Remembered receipt only when a value was kept", () => {
    renderDrawer(transaction({ remembered: null }));
    expect(screen.queryByTestId("money-remembered")).not.toBeInTheDocument();
    cleanup();

    renderDrawer(transaction());
    expect(screen.getByTestId("money-remembered")).toHaveTextContent(
      `Remembered: ${REMEMBERED.text}`,
    );
  });

  it("forgets the value from the receipt's ✕ and can undo it", async () => {
    renderDrawer(transaction());

    fireEvent.click(screen.getByRole("button", { name: "Forget this" }));

    await waitFor(() => expect(forgetMemory).toHaveBeenCalledWith("m-1"));
    await waitFor(() =>
      expect(screen.queryByTestId("money-remembered")).not.toBeInTheDocument(),
    );

    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
    await waitFor(() => expect(restoreMemory).toHaveBeenCalledWith("m-1"));
    expect(await screen.findByTestId("money-remembered")).toHaveTextContent(
      REMEMBERED.text,
    );
  });

  it("stays open to show a value the save just produced", async () => {
    const saved = transaction();
    const { onClose } = renderDrawer(
      transaction({ remembered: null }),
      vi.fn(async () => saved),
    );

    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    expect(await screen.findByTestId("money-remembered")).toHaveTextContent(
      REMEMBERED.text,
    );
    expect(onClose).not.toHaveBeenCalled();
  });

  it("closes after a save that kept nothing", async () => {
    const { onClose } = renderDrawer(
      transaction({ remembered: null }),
      vi.fn(async () => transaction({ remembered: null })),
    );

    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(onClose).toHaveBeenCalled());
  });
});

describe("Transaction drawer value link (#520)", () => {
  beforeEach(() => {
    vi.mocked(listTransactionEvidence).mockResolvedValue([]);
  });
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it("offers Saved / earned with… on an expense but not on income", () => {
    renderDrawer(transaction({ remembered: null }));
    expect(screen.getByTestId("value-link-row")).toBeInTheDocument();
    cleanup();

    renderDrawer(transaction({ direction: "income", remembered: null }));
    expect(screen.queryByTestId("value-link-row")).not.toBeInTheDocument();
  });
});

describe("Transaction drawer cashback", () => {
  beforeEach(() => {
    vi.mocked(listTransactionEvidence).mockResolvedValue([]);
  });
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it("lets the owner flip Cashback on a refund and saves it", async () => {
    const { onSave } = renderDrawer(
      transaction({ direction: "refund", remembered: null }),
    );
    const toggle = screen.getByRole("switch", {
      name: "Mark this refund as cashback",
    });
    expect(toggle).toHaveAttribute("aria-checked", "false");
    fireEvent.click(toggle);
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() =>
      expect(onSave).toHaveBeenCalledWith(
        expect.anything(),
        expect.objectContaining({ cashback: true, direction: "refund" }),
        false,
      ),
    );
  });

  it("offers Cashback only on a refund", () => {
    renderDrawer(transaction({ remembered: null }));
    expect(
      screen.queryByRole("switch", { name: "Mark this refund as cashback" }),
    ).not.toBeInTheDocument();
  });

  it("never sends Cashback for a row retyped away from refund", async () => {
    const { onSave } = renderDrawer(
      transaction({ direction: "refund", cashback: true, remembered: null }),
    );
    fireEvent.click(screen.getByRole("radio", { name: "Expense" }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() =>
      expect(onSave).toHaveBeenCalledWith(
        expect.anything(),
        expect.objectContaining({ cashback: false, direction: "expense" }),
        false,
      ),
    );
  });
});

describe("Transaction drawer payee rule default", () => {
  beforeEach(() => {
    vi.mocked(listTransactionEvidence).mockResolvedValue([]);
  });
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it("starts Always for the payee on only for a row waiting on a payee question", () => {
    renderDrawer(transaction({ status: "needs_review", payee_question: true }));
    expect(
      screen.getByRole("switch", { name: "Always for Fabindia" }),
    ).toHaveAttribute("aria-checked", "true");
    cleanup();

    renderDrawer(transaction({ status: "needs_review" }));
    expect(
      screen.getByRole("switch", { name: "Always for Fabindia" }),
    ).toHaveAttribute("aria-checked", "false");
  });
});
