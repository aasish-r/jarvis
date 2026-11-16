import { Drawer, EmptyState, SectionLabel, Text } from "../../ui";
import { formatInr, formatStatementDate } from "../../lib/money";
import type {
  FinanceCasKind,
  FinanceHolding,
  FinanceHoldingKind,
  FinanceHoldings,
} from "../../types/finance";

const KIND_LABELS: Record<FinanceHoldingKind, string> = {
  equity: "Shares",
  etf: "ETFs",
  mutual_fund: "Mutual funds",
  bond: "Bonds",
  other: "Other",
};

const KIND_ORDER: FinanceHoldingKind[] = [
  "equity",
  "etf",
  "mutual_fund",
  "bond",
  "other",
];

const SOURCE_LABELS: Record<FinanceCasKind, string> = {
  nsdl: "NSDL",
  cdsl: "CDSL",
  cams: "CAMS",
  kfintech: "KFintech",
};

interface Props {
  holdings: FinanceHoldings | null;
  open: boolean;
  onClose(): void;
}

/**
 * What the owner holds, as the last CAS statements value it — grouped by kind,
 * each with its units and value. Read from statements, never priced live.
 */
export function HoldingsDrawer({ holdings, open, onClose }: Props) {
  if (!open || !holdings) return null;
  const groups = KIND_ORDER.map((kind) => ({
    kind,
    rows: holdings.holdings.filter((row) => row.kind === kind),
  })).filter((group) => group.rows.length > 0);
  const sources = holdings.sources
    .map(
      (source) =>
        `${SOURCE_LABELS[source.kind]} ${formatStatementDate(source.as_of)}`,
    )
    .join(" · ");

  return (
    <Drawer
      open
      onClose={onClose}
      title="Holdings"
      testId="money-holdings-drawer"
    >
      <div className="space-y-5">
        <div>
          <Text
            as="div"
            variant="body-strong"
            className="tabular-nums"
            data-testid="money-holdings-total"
          >
            {formatInr(holdings.total_value_minor)}
          </Text>
          <Text variant="dim" className="block">
            {sources
              ? `From your statements: ${sources}. Not live prices.`
              : "Not live prices."}
          </Text>
        </div>
        {groups.length === 0 ? (
          <EmptyState>No holdings read yet.</EmptyState>
        ) : (
          groups.map((group) => (
            <section key={group.kind} data-testid={`holdings-${group.kind}`}>
              <div className="flex items-baseline justify-between gap-3">
                <SectionLabel>{KIND_LABELS[group.kind]}</SectionLabel>
                <Text variant="dim" className="tabular-nums">
                  {formatInr(
                    group.rows.reduce((sum, row) => sum + row.value_minor, 0),
                  )}
                </Text>
              </div>
              <ul className="mt-2 space-y-2">
                {group.rows.map((row) => (
                  <HoldingRow key={row.id} holding={row} />
                ))}
              </ul>
            </section>
          ))
        )}
      </div>
    </Drawer>
  );
}

function HoldingRow({ holding }: { holding: FinanceHolding }) {
  return (
    <li className="flex items-start justify-between gap-3">
      <div className="min-w-0">
        <Text variant="body" className="block break-words">
          {holding.name}
        </Text>
        <Text variant="dim" className="block tabular-nums">
          {`${holding.units} units`}
        </Text>
      </div>
      <Text variant="body" className="shrink-0 tabular-nums">
        {formatInr(holding.value_minor)}
      </Text>
    </li>
  );
}
