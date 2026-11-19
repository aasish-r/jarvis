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

import {
  deleteValueLink,
  getValueLink,
  listBills,
  putValueLink,
} from "../../api/finance";
import { ValueLinkRow } from "../../components/finance/ValueLinkRow";
import { ToastProvider } from "../../ui";
import type { FinanceBill, FinanceValueLink } from "../../types/finance";

function bill(overrides: Partial<FinanceBill> = {}): FinanceBill {
  return {
    id: "b-club",
    name: "Pantaloons club",
    amount_minor: 50000,
    due_on: "2026-12-01",
    next_due_on: "2026-12-01",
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
    created_at: "",
    updated_at: "",
    ...overrides,
  };
}

function link(overrides: Partial<FinanceValueLink> = {}): FinanceValueLink {
  return {
    id: "l-1",
    bill_id: "b-club",
    bill_name: "Pantaloons club",
    transaction_id: "t-1",
    kind: "saved",
    amount_minor: 10000,
    occurred_on: "2026-11-05",
    note: null,
    ...overrides,
  };
}

function renderRow() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <ValueLinkRow transactionId="t-1" />
      </ToastProvider>
    </QueryClientProvider>,
  );
}

describe("Saved / earned with… row", () => {
  beforeEach(() => {
    vi.mocked(getValueLink).mockResolvedValue(null);
    vi.mocked(listBills).mockResolvedValue([
      bill(),
      bill({ id: "b-old", name: "Old gym", is_active: false }),
    ]);
  });
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it("links a Bill with an amount and undoes it", async () => {
    vi.mocked(putValueLink).mockResolvedValue(link());
    vi.mocked(deleteValueLink).mockResolvedValue(undefined);
    renderRow();

    expect(await screen.findByText("Saved / earned with…")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("value-link-toggle"));
    const picker = await screen.findByTestId("value-link-picker");
    // Only active Bills are offered.
    expect(
      await within(picker).findByRole("button", {
        name: "Link Pantaloons club",
      }),
    ).toBeDisabled();
    expect(within(picker).queryByText("Old gym")).not.toBeInTheDocument();

    fireEvent.change(within(picker).getByLabelText("Amount in rupees"), {
      target: { value: "100" },
    });
    fireEvent.click(
      within(picker).getByRole("button", { name: "Link Pantaloons club" }),
    );

    await waitFor(() =>
      expect(putValueLink).toHaveBeenCalledWith("t-1", {
        bill_id: "b-club",
        kind: "saved",
        amount_minor: 10000,
      }),
    );
    expect(
      await screen.findByText("Saved ₹100 with Pantaloons club."),
    ).toBeInTheDocument();

    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
    await waitFor(() => expect(deleteValueLink).toHaveBeenCalledWith("t-1"));
  });

  it("links an earned amount", async () => {
    vi.mocked(putValueLink).mockResolvedValue(link({ kind: "earned" }));
    renderRow();

    fireEvent.click(await screen.findByTestId("value-link-toggle"));
    const picker = await screen.findByTestId("value-link-picker");
    fireEvent.change(within(picker).getByLabelText("Saved or earned"), {
      target: { value: "earned" },
    });
    fireEvent.change(within(picker).getByLabelText("Amount in rupees"), {
      target: { value: "250.50" },
    });
    fireEvent.click(
      await within(picker).findByRole("button", {
        name: "Link Pantaloons club",
      }),
    );

    await waitFor(() =>
      expect(putValueLink).toHaveBeenCalledWith("t-1", {
        bill_id: "b-club",
        kind: "earned",
        amount_minor: 25050,
      }),
    );
  });

  it("shows the existing link and removes it with an undo that puts it back", async () => {
    vi.mocked(getValueLink).mockResolvedValue(link());
    vi.mocked(deleteValueLink).mockResolvedValue(undefined);
    vi.mocked(putValueLink).mockResolvedValue(link());
    renderRow();

    expect(
      await screen.findByText("Saved ₹100 with Pantaloons club"),
    ).toBeInTheDocument();
    fireEvent.click(
      screen.getByRole("button", { name: "Remove saved / earned link" }),
    );
    await waitFor(() => expect(deleteValueLink).toHaveBeenCalledWith("t-1"));

    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
    await waitFor(() =>
      expect(putValueLink).toHaveBeenCalledWith("t-1", {
        bill_id: "b-club",
        kind: "saved",
        amount_minor: 10000,
        note: null,
      }),
    );
  });

  it("says so when the save fails", async () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    vi.mocked(putValueLink).mockRejectedValue(new Error("nope"));
    renderRow();

    fireEvent.click(await screen.findByTestId("value-link-toggle"));
    const picker = await screen.findByTestId("value-link-picker");
    fireEvent.change(within(picker).getByLabelText("Amount in rupees"), {
      target: { value: "5" },
    });
    fireEvent.click(
      await within(picker).findByRole("button", {
        name: "Link Pantaloons club",
      }),
    );

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Couldn't save that.",
    );
  });
});
