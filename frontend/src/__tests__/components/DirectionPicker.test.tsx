import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { DirectionPicker } from "../../components/finance/DirectionPicker";
import type { FinanceTransactionDirection } from "../../types/finance";

function Harness() {
  const [value, setValue] = useState<FinanceTransactionDirection>("expense");
  return <DirectionPicker value={value} onChange={setValue} />;
}

describe("DirectionPicker", () => {
  it("is one tab stop that arrow keys move through, wrapping", () => {
    render(<Harness />);
    const expense = screen.getByRole("radio", { name: "Expense" });
    const refund = screen.getByRole("radio", { name: "Refund" });
    const investment = screen.getByRole("radio", { name: "Investment" });

    expect(expense).toHaveAttribute("tabindex", "0");
    expect(refund).toHaveAttribute("tabindex", "-1");

    expense.focus();
    fireEvent.keyDown(expense, { key: "ArrowRight" });
    expect(refund).toHaveAttribute("aria-checked", "true");
    expect(refund).toHaveFocus();
    expect(refund).toHaveAttribute("tabindex", "0");

    fireEvent.keyDown(refund, { key: "ArrowLeft" });
    fireEvent.keyDown(expense, { key: "ArrowLeft" });
    expect(investment).toHaveAttribute("aria-checked", "true");
    expect(investment).toHaveFocus();
  });
});
