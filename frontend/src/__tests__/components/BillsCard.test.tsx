import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { BillsCard } from "../../components/finance/BillsCard";
import type { FinanceBill } from "../../types/finance";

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
    created_at: "2026-10-01T00:00:00Z",
    updated_at: "2026-10-01T00:00:00Z",
    ...overrides,
  };
}

function renderCard(bills: FinanceBill[] = [bill()]) {
  const onUpdate = vi.fn();
  const onDelete = vi.fn();
  const onCreate = vi.fn();
  render(
    <BillsCard
      bills={bills}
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
