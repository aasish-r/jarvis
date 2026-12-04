import { Card, OptionRow, SectionLabel, Text } from "../../ui";
import { formatInr, formatShortDate } from "../../lib/money";
import type {
  FinanceHoldings,
  FinanceLoans,
  FinanceOverview,
  FinanceWallets,
} from "../../types/finance";
import { AvailableLine } from "./AvailableLine";
import { LoanLines } from "./LoanCard";
import { WalletLines } from "./WalletsCard";

interface Props {
  overview?: FinanceOverview;
  /** Shown in place of Available when its read failed. */
  availableError?: React.ReactNode;
  loans?: FinanceLoans | null;
  wallets?: FinanceWallets | null;
  holdings?: FinanceHoldings | null;
  onSetBalance(accountId: string, balanceMinor: number): Promise<void>;
  onShowHoldings(): void;
}

/**
 * Everything that is true today, above the month stepper: Available, one quiet
 * line per loan, per wallet, and for holdings. These never follow the month
 * picked below. A line with no data is left out; with none, so is the section.
 */
export function TodaySection({
  overview,
  availableError,
  loans,
  wallets,
  holdings,
  onSetBalance,
  onShowHoldings,
}: Props) {
  const hasAvailable = Boolean(overview?.window && overview.components);
  const hasLoans = Boolean(loans && loans.loans.length > 0);
  const hasWallets = Boolean(wallets && wallets.wallets.length > 0);
  const hasHoldings = Boolean(holdings?.as_of);
  if (
    !availableError &&
    !hasAvailable &&
    !hasLoans &&
    !hasWallets &&
    !hasHoldings
  ) {
    return null;
  }
  return (
    <Card data-testid="money-today" padding="sm" className="space-y-1">
      <SectionLabel>Today</SectionLabel>
      {availableError ??
        (overview && hasAvailable ? (
          <AvailableLine overview={overview} />
        ) : null)}
      <LoanLines loans={loans} />
      <WalletLines wallets={wallets} onSetBalance={onSetBalance} />
      {holdings?.as_of ? (
        <OptionRow
          variant="flush"
          data-testid="money-holdings-line"
          onClick={onShowHoldings}
        >
          <span className="flex w-full items-baseline justify-between gap-3">
            <Text variant="body">
              {`Holdings · ${formatInr(holdings.total_value_minor)} · as of ${formatShortDate(holdings.as_of)}`}
            </Text>
            <Text variant="dim" aria-hidden="true">
              ▸
            </Text>
          </span>
        </OptionRow>
      ) : null}
    </Card>
  );
}
