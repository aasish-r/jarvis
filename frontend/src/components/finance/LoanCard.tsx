import { Banner, Card, SectionLabel, Text } from "../../ui";
import { formatInr, formatShortDate } from "../../lib/money";
import type { FinanceLoan, FinanceLoans } from "../../types/finance";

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

function LoanRow({ loan }: { loan: FinanceLoan }) {
  const shortfall = loan.shortfall_minor ?? 0;
  return (
    <div className="space-y-2" data-testid={`money-loan-${loan.account_id}`}>
      <div className="flex items-baseline justify-between gap-3">
        <div className="min-w-0">
          <Text variant="body">{loan.name}</Text>
          {loan.institution ? (
            <Text variant="muted" className="block">
              {loan.institution}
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
      {loan.drawing_power_minor !== null ? (
        <Figure
          label="Drawing power"
          value={formatInr(loan.drawing_power_minor)}
        />
      ) : null}
      {loan.dp_to_loan_percent !== null ? (
        <Figure label="DP to Loan" value={`${loan.dp_to_loan_percent}%`} />
      ) : null}
      {loan.pledged_value_minor !== null ? (
        <Figure
          label="Pledged value"
          value={formatInr(loan.pledged_value_minor)}
        />
      ) : null}
      {loan.outstanding_interest_minor ? (
        <Figure
          label="Interest"
          value={formatInr(loan.outstanding_interest_minor)}
          testId="loan-interest"
        />
      ) : null}
      {loan.outstanding_charges_minor ? (
        <Figure
          label="Charges"
          value={formatInr(loan.outstanding_charges_minor)}
          testId="loan-charges"
        />
      ) : null}
      {loan.as_of ? (
        <Text variant="dim" className="block">
          {`as of ${formatShortDate(loan.as_of)}`}
        </Text>
      ) : null}
      {loan.low_coverage ? (
        <Banner variant="inline" icon="⚠">
          <span data-testid="loan-shortfall">
            {shortfall > 0
              ? `Shortfall ${formatInr(shortfall)}: ${loan.institution ?? "The lender"} may ask you to add shares or repay`
              : `Coverage is low: ${loan.institution ?? "The lender"} may ask you to add shares or repay`}
          </span>
        </Banner>
      ) : null}
    </div>
  );
}

/**
 * What is owed on each loan and how well the pledged shares cover it. Loans
 * are debts held beside the month, never part of Available.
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
