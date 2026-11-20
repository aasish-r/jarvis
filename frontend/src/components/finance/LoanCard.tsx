import { Banner, Card, SectionLabel, Text } from "../../ui";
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

const WARNING = "the lender may ask you to add collateral or repay";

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

function LoanRow({ loan }: { loan: FinanceLoan }) {
  const shortfall = loan.shortfall_minor ?? 0;
  const subtitle = [
    loan.loan_kind ? KIND_LABELS[loan.loan_kind] : undefined,
    loan.institution,
  ]
    .filter(Boolean)
    .join(" · ");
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
  return (
    <div className="space-y-2" data-testid={`money-loan-${loan.account_id}`}>
      <div className="flex items-baseline justify-between gap-3">
        <div className="min-w-0">
          <Text variant="body">{loan.name}</Text>
          {subtitle ? (
            <Text variant="muted" className="block" data-testid="loan-kind">
              {subtitle}
            </Text>
          ) : null}
        </div>
        <div className="text-right">
          <Text variant="muted" className="block">
            Owed
          </Text>
          <Text
            variant="body-strong"
            className="font-medium tabular-nums"
            data-testid="loan-owed"
          >
            {formatInr(loan.outstanding_minor)}
          </Text>
        </div>
      </div>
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
      {loan.low_coverage ? (
        <Banner variant="inline" icon="⚠">
          <span data-testid="loan-shortfall">
            {shortfall > 0
              ? `Short by ${formatInr(shortfall)}: ${WARNING}`
              : `Cover is below 100%: ${WARNING}`}
          </span>
        </Banner>
      ) : null}
    </div>
  );
}

/**
 * What is owed on each loan, from any lender, and the figures its newest report
 * stated. Loans are debts held beside the month, never part of Available.
 */
export function LoanCard({ loans }: Props) {
  if (!loans || loans.loans.length === 0) return null;
  return (
    <Card data-testid="money-loans" padding="sm" className="space-y-4">
      <SectionLabel>Loan</SectionLabel>
      {loans.loans.map((loan) => (
        <LoanRow key={loan.account_id} loan={loan} />
      ))}
    </Card>
  );
}
