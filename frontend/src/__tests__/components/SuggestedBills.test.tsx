import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { BillsCard } from "../../components/finance/BillsCard";
import { SuggestedBills } from "../../components/finance/SuggestedBills";
import type { FinanceBill, FinanceSuggestedBill } from "../../types/finance";

function suggestion(
  overrides: Partial<FinanceSuggestedBill> = {},
): FinanceSuggestedBill {
  return {
    payee_match_key: "netflix",
    name: "Netflix",
    cadence: "monthly",
    recurrence: "monthly",
    amount_minor: 49900,
    due_on: "2026-12-03",
    last_charged_on: "2026-11-03",
    head_id: null,
    ...overrides,
  };
}

describe("SuggestedBills", () => {
  it("offers a monthly payee and creates it with one tap", async () => {
    const onAdd = vi.fn().mockResolvedValue(undefined);
    render(
      <SuggestedBills
        suggestions={[suggestion()]}
        onAdd={onAdd}
        onDismiss={vi.fn()}
      />,
    );

    expect(
      screen.getByText("Looks like Netflix ₹499/mo — track it?"),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Track Netflix" }));

    await waitFor(() => expect(onAdd).toHaveBeenCalledTimes(1));
    expect(onAdd).toHaveBeenCalledWith(suggestion());
  });

  it("offers a single likely-yearly charge as a yearly Bill", () => {
    render(
      <SuggestedBills
        suggestions={[
          suggestion({
            payee_match_key: "hdfc bank",
            name: "HDFC Bank",
            cadence: "likely_yearly",
            recurrence: "yearly",
            amount_minor: 1250000,
            due_on: "2027-02-10",
            last_charged_on: "2026-02-10",
          }),
        ]}
        onAdd={vi.fn()}
        onDismiss={vi.fn()}
      />,
    );

    const row = screen.getByTestId("finance-suggested-bill-hdfc bank");
    expect(row).toHaveTextContent("HDFC Bank ₹12,500 on 10 Feb looks yearly");
    expect(screen.getByText("Yearly?")).toBeInTheDocument();
  });

  it("dismisses a suggestion as Not a bill without creating a Bill", async () => {
    const onAdd = vi.fn().mockResolvedValue(undefined);
    const onDismiss = vi.fn().mockResolvedValue(undefined);
    render(
      <SuggestedBills
        suggestions={[suggestion()]}
        onAdd={onAdd}
        onDismiss={onDismiss}
      />,
    );

    fireEvent.click(
      screen.getByRole("button", { name: "Not a bill: Netflix" }),
    );

    await waitFor(() => expect(onDismiss).toHaveBeenCalledWith(suggestion()));
    expect(onAdd).not.toHaveBeenCalled();
  });

  it("says so when the dismissal did not save", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    const onDismiss = vi.fn().mockRejectedValue(new Error("nope"));
    render(
      <SuggestedBills
        suggestions={[suggestion()]}
        onAdd={vi.fn()}
        onDismiss={onDismiss}
      />,
    );

    fireEvent.click(
      screen.getByRole("button", { name: "Not a bill: Netflix" }),
    );

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "That didn't save",
    );
  });

  it("renders nothing without suggestions", () => {
    const { container } = render(
      <SuggestedBills suggestions={[]} onAdd={vi.fn()} onDismiss={vi.fn()} />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("says so when the Bill did not save, and stays tappable", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    const onAdd = vi.fn().mockRejectedValue(new Error("nope"));
    render(
      <SuggestedBills
        suggestions={[suggestion()]}
        onAdd={onAdd}
        onDismiss={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Track Netflix" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "That didn't save",
    );
    expect(screen.getByRole("button", { name: "Track Netflix" })).toBeEnabled();
  });
});

describe("BillsCard yearly and paid Bills", () => {
  it("marks a yearly Bill and the cycle's attached payment", () => {
    const bill: FinanceBill = {
      id: "b-prime",
      name: "Prime",
      amount_minor: 149900,
      due_on: "2026-12-03",
      next_due_on: "2026-12-03",
      recurrence: "yearly",
      is_active: true,
      head_id: null,
      account_id: null,
      currency: "INR",
      payee_match_key: "amazon prime",
      paid_on: "2026-11-15",
      benefit_rule: null,
      value: null,
      renewal_prompt: "on",
      created_at: "2026-10-01T00:00:00Z",
      updated_at: "2026-10-01T00:00:00Z",
    };
    render(
      <BillsCard
        bills={[bill]}
        onCreate={vi.fn()}
        onUpdate={vi.fn()}
        onDelete={vi.fn()}
      />,
    );

    expect(screen.getByText("Yearly")).toBeInTheDocument();
    expect(screen.getByText("Paid 15 Nov")).toBeInTheDocument();
  });
});
