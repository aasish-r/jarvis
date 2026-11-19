import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { BillsCard } from "../../components/finance/BillsCard";
import type { FinanceAccount, FinanceBill } from "../../types/finance";

function bill(overrides: Partial<FinanceBill> = {}): FinanceBill {
  return {
    id: "b-rent",
    name: "Rent",
    amount_minor: 2200000,
    due_on: "2026-11-01",
    next_due_on: "2026-11-01",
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
    ...overrides,
  };
}

function account(overrides: Partial<FinanceAccount> = {}): FinanceAccount {
  return {
    id: "a-bank",
    name: "HDFC Savings",
    kind: "bank",
    institution: null,
    last4: null,
    balance_minor: 0,
    currency: "INR",
    is_archived: false,
    discovered: false,
    balance_as_of: null,
    created_at: "2026-10-01T00:00:00Z",
    updated_at: "2026-10-01T00:00:00Z",
    ...overrides,
  };
}

const ACCOUNTS = [
  account(),
  account({ id: "a-card", name: "Infinia", kind: "credit_card" }),
];

function renderCard(bills: FinanceBill[] = [bill()]) {
  const onUpdate = vi.fn();
  const onDelete = vi.fn();
  const onCreate = vi.fn();
  render(
    <BillsCard
      bills={bills}
      accounts={ACCOUNTS}
      onCreate={onCreate}
      onUpdate={onUpdate}
      onDelete={onDelete}
    />,
  );
  return { onUpdate, onDelete, onCreate };
}

describe("BillsCard row layout", () => {
  it("keeps the bill name fully legible above its date and actions", () => {
    renderCard([bill(), bill({ id: "b-netflix", name: "Netflix" })]);

    const row = screen.getByTestId("finance-bill-b-rent");
    // The name must not be truncated by the Edit/Pause/Delete cluster.
    expect(screen.getByText("Rent")).not.toHaveClass("truncate");
    expect(screen.getByText("Netflix")).not.toHaveClass("truncate");
    expect(within(row).getByText("Monthly")).toBeInTheDocument();
    expect(within(row).getByText(/Next 1 Nov · ₹22,000/)).toBeInTheDocument();
    expect(
      within(row).getByRole("button", { name: "Edit Rent" }),
    ).toBeInTheDocument();
    expect(
      within(row).getByRole("button", { name: "Pause Rent" }),
    ).toBeInTheDocument();
    expect(
      within(row).getByRole("button", { name: "Delete Rent" }),
    ).toBeInTheDocument();
  });

  it("shows a Paused chip and a Resume action for a paused bill", () => {
    renderCard([bill({ is_active: false })]);

    const row = screen.getByTestId("finance-bill-b-rent");
    expect(within(row).getByText("Paused")).toBeInTheDocument();
    expect(
      within(row).getByRole("button", { name: "Resume Rent" }),
    ).toBeInTheDocument();
  });

  it("toggles the pause through the ordinary update", () => {
    const { onUpdate } = renderCard();

    fireEvent.click(screen.getByRole("button", { name: "Pause Rent" }));

    expect(onUpdate).toHaveBeenCalledWith("b-rent", { is_active: false });
  });
});

describe("BillsCard renewal prompt (#521)", () => {
  it("turns the prompt off and on through the ordinary update", () => {
    const { onUpdate } = renderCard();

    fireEvent.click(
      screen.getByRole("switch", { name: "Ask before Rent renews" }),
    );

    expect(onUpdate).toHaveBeenCalledWith("b-rent", {
      renewal_prompt: "never",
    });
  });

  it("shows a Bill that was set to never as off, and turns it back on", () => {
    const { onUpdate } = renderCard([bill({ renewal_prompt: "never" })]);

    const toggle = screen.getByRole("switch", {
      name: "Ask before Rent renews",
    });
    expect(toggle).toHaveAttribute("aria-checked", "false");
    fireEvent.click(toggle);

    expect(onUpdate).toHaveBeenCalledWith("b-rent", { renewal_prompt: "on" });
  });

  it("offers no prompt on a one-off Bill", () => {
    renderCard([bill({ recurrence: "none" })]);

    expect(
      screen.queryByRole("switch", { name: "Ask before Rent renews" }),
    ).toBeNull();
  });
});

describe("BillsCard value ledger (#520)", () => {
  it("shows paid, got back, net and last used for the cycle", () => {
    renderCard([
      bill({
        id: "b-fee",
        name: "Infinia fee",
        value: {
          paid_minor: 250000,
          saved_minor: 200000,
          earned_minor: 110000,
          got_back_minor: 310000,
          net_minor: 60000,
          last_used_on: "2026-11-12",
        },
      }),
    ]);

    expect(screen.getByTestId("finance-bill-value-b-fee")).toHaveTextContent(
      "Paid ₹2,500 · Got back ₹3,100 (saved ₹2,000, earned ₹1,100) · Net +₹600 · last used 12 Nov",
    );
  });

  it("shows only what was paid, and a negative net, honestly", () => {
    renderCard([
      bill({
        id: "b-a",
        value: {
          paid_minor: 100000,
          saved_minor: 0,
          earned_minor: 0,
          got_back_minor: 0,
          net_minor: -100000,
          last_used_on: null,
        },
      }),
      bill({
        id: "b-b",
        value: {
          paid_minor: 100000,
          saved_minor: 25000,
          earned_minor: 0,
          got_back_minor: 25000,
          net_minor: -75000,
          last_used_on: "2026-11-02",
        },
      }),
    ]);

    expect(screen.getByTestId("finance-bill-value-b-a")).toHaveTextContent(
      /^Paid ₹1,000$/,
    );
    expect(screen.getByTestId("finance-bill-value-b-b")).toHaveTextContent(
      "Net −₹750",
    );
  });

  it("has no ledger line while the Bill has nothing to show", () => {
    renderCard();
    expect(
      screen.queryByTestId("finance-bill-value-b-rent"),
    ).not.toBeInTheDocument();
  });

  it("saves a benefit rule from the percent and payee", async () => {
    const { onUpdate } = renderCard();

    fireEvent.click(screen.getByRole("button", { name: "Edit Rent" }));
    fireEvent.change(screen.getByLabelText("Percent off"), {
      target: { value: "10" },
    });
    fireEvent.change(screen.getByLabelText("Benefit payee"), {
      target: { value: "Pantaloons" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() =>
      expect(onUpdate).toHaveBeenCalledWith(
        "b-rent",
        expect.objectContaining({
          benefit_rule: { kind: "percent_off", rate: 0.1, payee: "Pantaloons" },
        }),
      ),
    );
  });

  it("refuses half a benefit and clears one that is blanked", async () => {
    const { onUpdate } = renderCard([
      bill({
        benefit_rule: {
          kind: "percent_off",
          rate: 0.1,
          payee_match_key: "pantaloons",
        },
      }),
    ]);

    fireEvent.click(screen.getByRole("button", { name: "Edit Rent" }));
    expect(screen.getByLabelText("Percent off")).toHaveValue("10");
    expect(screen.getByLabelText("Benefit payee")).toHaveValue("pantaloons");

    fireEvent.change(screen.getByLabelText("Benefit payee"), {
      target: { value: "" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "A benefit needs a percent off",
    );
    expect(onUpdate).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText("Percent off"), {
      target: { value: "" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() =>
      expect(onUpdate).toHaveBeenCalledWith(
        "b-rent",
        expect.objectContaining({ benefit_rule: null }),
      ),
    );
  });
});

describe("BillsCard payee and card (#534)", () => {
  it("creates a Bill with its payee and card", async () => {
    const { onCreate } = renderCard([]);
    onCreate.mockResolvedValue(undefined);

    fireEvent.click(screen.getByRole("button", { name: "Add bill" }));
    fireEvent.change(screen.getByLabelText("Name"), {
      target: { value: "Infinia fee" },
    });
    fireEvent.change(screen.getByLabelText("Amount"), {
      target: { value: "12500" },
    });
    fireEvent.change(screen.getByLabelText("Payee"), {
      target: { value: " hdfc card " },
    });
    fireEvent.change(screen.getByLabelText("Card or account"), {
      target: { value: "a-card" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Add Bill" }));

    await waitFor(() =>
      expect(onCreate).toHaveBeenCalledWith(
        expect.objectContaining({
          payee_match_key: "hdfc card",
          account_id: "a-card",
        }),
      ),
    );
  });

  it("lists cards before other accounts, after No card", () => {
    renderCard([]);
    fireEvent.click(screen.getByRole("button", { name: "Add bill" }));
    const options = within(screen.getByLabelText("Card or account"))
      .getAllByRole("option")
      .map((o) => o.textContent);
    expect(options).toEqual(["No card", "Infinia", "HDFC Savings"]);
  });

  it("pre-fills on edit and clears both when blanked", async () => {
    const { onUpdate } = renderCard([
      bill({ payee_match_key: "netflix", account_id: "a-card" }),
    ]);
    onUpdate.mockResolvedValue(undefined);

    fireEvent.click(screen.getByRole("button", { name: "Edit Rent" }));
    expect(screen.getByLabelText("Payee")).toHaveValue("netflix");
    expect(screen.getByLabelText("Card or account")).toHaveValue("a-card");

    fireEvent.change(screen.getByLabelText("Payee"), { target: { value: "" } });
    fireEvent.change(screen.getByLabelText("Card or account"), {
      target: { value: "" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() =>
      expect(onUpdate).toHaveBeenCalledWith(
        "b-rent",
        expect.objectContaining({ payee_match_key: null, account_id: null }),
      ),
    );
  });
});
