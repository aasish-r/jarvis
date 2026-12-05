import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { LoanLines } from "../../components/finance/LoanCard";
import type { FinanceLoan, FinanceLoans } from "../../types/finance";

function loan(over: Partial<FinanceLoan> = {}): FinanceLoan {
  return {
    account_id: "a1",
    name: "Securities loan",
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
    loan_kind: "securities",
    emi_minor: null,
    next_due_on: null,
    interest_rate_percent: null,
    as_of: "2026-11-15",
    low_coverage: false,
    note: null,
    ...over,
  };
}

function data(...loans: FinanceLoan[]): FinanceLoans {
  return { loans, total_outstanding_minor: 0 };
}

function homeLoan(): FinanceLoan {
  return loan({
    account_id: "h1",
    name: "House",
    institution: "HDFC Bank",
    loan_kind: "home",
    sanction_minor: null,
    outstanding_minor: 124_000_000,
    drawing_power_minor: null,
    available_for_disbursement_minor: null,
    dp_to_loan_percent: null,
    pledged_value_minor: null,
    emi_minor: 2_450_000,
    next_due_on: "2026-12-05",
    interest_rate_percent: "8.6",
  });
}

function openLine(id: string) {
  fireEvent.click(
    within(screen.getByTestId(`money-loan-line-${id}`)).getAllByRole(
      "button",
    )[0],
  );
}

describe("LoanLines", () => {
  it("shows lender, owed and cover on the line, and the rest when opened", () => {
    render(<LoanLines loans={data(loan())} />);
    const line = screen.getByTestId("money-loan-line-a1");
    expect(line).toHaveTextContent("Loan · Bajaj Finserv");
    expect(screen.getByTestId("loan-owed")).toHaveTextContent("₹9,80,000");
    expect(line).toHaveTextContent("cover 122.45%");
    expect(screen.queryByTestId("loan-shortfall")).not.toBeInTheDocument();
    expect(screen.queryByTestId("loan-can-draw")).not.toBeInTheDocument();

    openLine("a1");
    expect(screen.getByTestId("loan-kind")).toHaveTextContent(
      "Loan against securities",
    );
    expect(screen.getByTestId("loan-limit")).toHaveTextContent("₹12,00,000");
    expect(screen.getByTestId("loan-can-draw")).toHaveTextContent("₹2,20,000");
    expect(screen.getByTestId("loan-cover")).toHaveTextContent("122.45%");
    expect(screen.getByTestId("loan-collateral")).toHaveTextContent(
      "₹24,00,000",
    );
    expect(line).toHaveTextContent("as of 15 Nov");
    expect(screen.queryByTestId("loan-emi")).not.toBeInTheDocument();
    expect(screen.queryByTestId("loan-rate")).not.toBeInTheDocument();
  });

  it("shows a term loan's EMI, next due and rate and no collateral rows", () => {
    render(<LoanLines loans={data(homeLoan())} />);
    expect(screen.getByTestId("loan-owed")).toHaveTextContent("₹12,40,000");
    expect(screen.getByTestId("money-loan-line-h1")).toHaveTextContent(
      "Loan · HDFC Bank",
    );
    openLine("h1");
    expect(screen.getByTestId("loan-emi")).toHaveTextContent("₹24,500");
    expect(screen.getByTestId("loan-next-due")).toHaveTextContent("5 Dec");
    expect(screen.getByTestId("loan-rate")).toHaveTextContent("8.6%");
    for (const id of [
      "loan-can-draw",
      "loan-collateral",
      "loan-cover",
      "loan-shortfall",
    ]) {
      expect(screen.queryByTestId(id)).not.toBeInTheDocument();
    }
  });

  it("says short by on the line, with no tap, only when coverage is low", () => {
    const { rerender } = render(<LoanLines loans={data(loan())} />);
    expect(screen.queryByTestId("loan-shortfall")).not.toBeInTheDocument();
    rerender(
      <LoanLines
        loans={data(loan({ low_coverage: true, shortfall_minor: 5_000_000 }))}
      />,
    );
    expect(screen.getByTestId("loan-shortfall")).toHaveTextContent(
      "short by ₹50,000",
    );
    rerender(
      <LoanLines
        loans={data(
          loan({
            low_coverage: true,
            shortfall_minor: null,
            dp_to_loan_percent: "96.00",
          }),
        )}
      />,
    );
    expect(screen.getByTestId("loan-shortfall")).toHaveTextContent(
      "cover below 100%",
    );
  });

  it("renders nothing without loans", () => {
    const { container, rerender } = render(<LoanLines loans={data()} />);
    expect(container).toBeEmptyDOMElement();
    rerender(<LoanLines loans={null} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("shows interest and charges only when non-zero", () => {
    const { rerender } = render(
      <LoanLines
        loans={data(
          loan({ outstanding_interest_minor: 0, outstanding_charges_minor: 0 }),
        )}
      />,
    );
    openLine("a1");
    expect(screen.queryByTestId("loan-interest")).not.toBeInTheDocument();
    expect(screen.queryByTestId("loan-charges")).not.toBeInTheDocument();
    rerender(
      <LoanLines loans={data(loan({ outstanding_interest_minor: 123_400 }))} />,
    );
    expect(screen.getByTestId("loan-interest")).toHaveTextContent("₹1,234");
  });
});
