import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { LoanCard } from "../../components/finance/LoanCard";
import type { FinanceLoan, FinanceLoans } from "../../types/finance";

function loan(over: Partial<FinanceLoan> = {}): FinanceLoan {
  return {
    account_id: "a1",
    name: "Bajaj loan against securities",
    institution: "Bajaj",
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
    ...over,
  };
}

function data(...loans: FinanceLoan[]): FinanceLoans {
  return { loans, total_outstanding_minor: 0 };
}

describe("LoanCard", () => {
  it("renders the figures", () => {
    render(<LoanCard loans={data(loan())} />);
    const card = screen.getByTestId("money-loans");
    expect(screen.getByTestId("loan-owed")).toHaveTextContent("₹9,80,000");
    expect(card).toHaveTextContent("Drawing power");
    expect(card).toHaveTextContent("₹12,00,000");
    expect(card).toHaveTextContent("122.45%");
    expect(card).toHaveTextContent("₹24,00,000");
    expect(card).toHaveTextContent("as of 15 Nov");
    expect(card).not.toHaveTextContent("Available");
  });

  it("warns about a shortfall only when coverage is low", () => {
    const { rerender } = render(<LoanCard loans={data(loan())} />);
    expect(screen.queryByTestId("loan-shortfall")).not.toBeInTheDocument();
    rerender(
      <LoanCard
        loans={data(loan({ low_coverage: true, shortfall_minor: 5_000_000 }))}
      />,
    );
    expect(screen.getByTestId("loan-shortfall")).toHaveTextContent(
      "Shortfall ₹50,000: Bajaj may ask you to add shares or repay",
    );
  });

  it("renders nothing without loans", () => {
    const { container, rerender } = render(<LoanCard loans={data()} />);
    expect(container).toBeEmptyDOMElement();
    rerender(<LoanCard loans={null} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("shows interest and charges only when non-zero", () => {
    const { rerender } = render(
      <LoanCard
        loans={data(
          loan({ outstanding_interest_minor: 0, outstanding_charges_minor: 0 }),
        )}
      />,
    );
    expect(screen.queryByTestId("loan-interest")).not.toBeInTheDocument();
    expect(screen.queryByTestId("loan-charges")).not.toBeInTheDocument();
    rerender(
      <LoanCard loans={data(loan({ outstanding_interest_minor: 123_400 }))} />,
    );
    expect(screen.getByTestId("loan-interest")).toHaveTextContent("₹1,234");
  });
});
