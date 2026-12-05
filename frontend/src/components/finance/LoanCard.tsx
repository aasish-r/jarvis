import { useState } from "react";
import { OptionRow, Text } from "../../ui";
import { formatInr, formatShortDate } from "../../lib/money";
import type {
  FinanceLoan,
  FinanceLoanKind,
  FinanceLoans,
} from "../../types/finance";

const KIND_LABELS: Partial<Record<FinanceLoanKind, string>> = {
  securities: "Loan against securities",
  home: "Home loan",
  personal: "Personal loan",
  vehicle: "Vehicle loan",
  education: "Education loan",
  gold: "Gold loan",
  business: "Business loan",
  credit_line: "Credit line",
};

interface Props {
  /** Absent until read, and null when the read isn't shipped. */
  loans?: FinanceLoans | null;
}

function Figure({
  label,
  value,
  testId,
}: {
  label: string;
  value: string;
  testId?: string;
}) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <Text variant="muted">{label}</Text>
      <Text variant="body" className="tabular-nums" data-testid={testId}>
        {value}
      </Text>
    </div>
  );
}

function money(minor: number | null | undefined): string | null {
  return minor === null || minor === undefined ? null : formatInr(minor);
}

function LoanLine({ loan }: { loan: FinanceLoan }) {
  const [open, setOpen] = useState(false);
  const shortfall = loan.shortfall_minor ?? 0;
  const figures: Array<[string, string | null, string]> = [
    ["Limit", money(loan.drawing_power_minor), "loan-limit"],
    [
      "Can still draw",
      money(loan.available_for_disbursement_minor),
      "loan-can-draw",
    ],
    ["Collateral", money(loan.pledged_value_minor), "loan-collateral"],
    [
      "Cover",
      loan.dp_to_loan_percent === null ? null : `${loan.dp_to_loan_percent}%`,
      "loan-cover",
    ],
    ["EMI", money(loan.emi_minor), "loan-emi"],
    [
      "Next due",
      loan.next_due_on ? formatShortDate(loan.next_due_on) : null,
      "loan-next-due",
    ],
    [
      "Rate",
      loan.interest_rate_percent ? `${loan.interest_rate_percent}%` : null,
      "loan-rate",
    ],
    [
      "Interest",
      loan.outstanding_interest_minor
        ? formatInr(loan.outstanding_interest_minor)
        : null,
      "loan-interest",
    ],
    [
      "Charges",
      loan.outstanding_charges_minor
        ? formatInr(loan.outstanding_charges_minor)
        : null,
      "loan-charges",
    ],
  ];
  const lender = loan.institution || loan.name;
  return (
    <div data-testid={`money-loan-line-${loan.account_id}`}>
      <OptionRow
        variant="flush"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
      >
        <span className="flex w-full items-baseline justify-between gap-3">
          <span className="flex min-w-0 flex-wrap items-baseline gap-x-2">
            <Text variant="body">{`Loan · ${lender}`}</Text>
            <Text variant="muted" className="tabular-nums">
              <span data-testid="loan-owed">
                {formatInr(loan.outstanding_minor)}
              </span>
              {" owed"}
            </Text>
            {loan.low_coverage ? (
              <Text variant="muted" tone="danger" data-testid="loan-shortfall">
                {shortfall > 0
                  ? `short by ${formatInr(shortfall)}`
                  : "cover below 100%"}
              </Text>
            ) : loan.dp_to_loan_percent !== null ? (
              <Text variant="muted" className="tabular-nums">
                {`cover ${loan.dp_to_loan_percent}%`}
              </Text>
            ) : null}
          </span>
          <Text variant="dim" aria-hidden="true">
            {open ? "▾" : "▸"}
          </Text>
        </span>
      </OptionRow>
      {open ? (
        <div
          className="space-y-1 px-2 pb-2 pt-1"
          data-testid={`money-loan-${loan.account_id}`}
        >
          {loan.loan_kind && KIND_LABELS[loan.loan_kind] ? (
            <Text variant="muted" className="block" data-testid="loan-kind">
              {KIND_LABELS[loan.loan_kind]}
            </Text>
          ) : null}
          {loan.low_coverage ? (
            <Text variant="muted" tone="danger" className="block">
              The lender may ask you to add collateral or repay.
            </Text>
          ) : null}
          {figures.map(([label, value, testId]) =>
            value === null ? null : (
              <Figure key={label} label={label} value={value} testId={testId} />
            ),
          )}
          {loan.as_of ? (
            <Text variant="dim" className="block">
              {`as of ${formatShortDate(loan.as_of)}`}
            </Text>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

/**
 * One quiet line per loan, from any lender, inside the Today section: lender,
 * what is owed and the cover; a short loan says so in red with no tap. The
 * line opens the other figures its newest report stated. Loans are debts held
 * beside the month, never part of Available.
 */
export function LoanLines({ loans }: Props) {
  if (!loans || loans.loans.length === 0) return null;
  return (
    <>
      {loans.loans.map((loan) => (
        <LoanLine key={loan.account_id} loan={loan} />
      ))}
    </>
  );
}
