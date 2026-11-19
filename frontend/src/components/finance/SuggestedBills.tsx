import { useState } from "react";
import { Button, Card, Chip, SectionLabel, Text } from "../../ui";
import { formatInr, formatShortDate } from "../../lib/money";
import type { FinanceSuggestedBill } from "../../types/finance";

interface Props {
  suggestions: FinanceSuggestedBill[];
  /** Create the Bill the suggestion describes (one tap, no form). */
  onAdd(suggestion: FinanceSuggestedBill): Promise<void>;
  /** Turn the suggestion down for good ("Not a bill"). */
  onDismiss(suggestion: FinanceSuggestedBill): Promise<void>;
}

function describe(suggestion: FinanceSuggestedBill): string {
  const amount = formatInr(suggestion.amount_minor);
  if (suggestion.cadence === "monthly") {
    return `Looks like ${suggestion.name} ${amount}/mo — track it?`;
  }
  if (suggestion.cadence === "yearly") {
    return `Looks like ${suggestion.name} ${amount}/yr — track it?`;
  }
  return `${suggestion.name} ${amount} on ${formatShortDate(suggestion.last_charged_on)} looks yearly — track it?`;
}

/**
 * Bills the recurring detector found in the ledger. A tap creates the Bill with
 * its payee attached, so the Expenses that pay it attach on their own.
 */
export function SuggestedBills({ suggestions, onAdd, onDismiss }: Props) {
  const [adding, setAdding] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);

  if (suggestions.length === 0) return null;

  async function run(
    suggestion: FinanceSuggestedBill,
    action: (suggestion: FinanceSuggestedBill) => Promise<void>,
  ) {
    setAdding(suggestion.payee_match_key);
    setFailed(null);
    try {
      await action(suggestion);
    } catch (err) {
      console.error("Suggested Bill failed", err);
      setFailed(suggestion.payee_match_key);
    } finally {
      setAdding(null);
    }
  }

  return (
    <Card data-testid="finance-suggested-bills" padding="md">
      <SectionLabel>Suggested Bills</SectionLabel>
      <ul className="mt-3 space-y-3">
        {suggestions.map((suggestion) => (
          <li
            key={suggestion.payee_match_key}
            data-testid={`finance-suggested-bill-${suggestion.payee_match_key}`}
            className="flex flex-col gap-1"
          >
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
              <Text className="break-words">{describe(suggestion)}</Text>
              {suggestion.cadence === "likely_yearly" ? (
                <Chip variant="outline" micro>
                  Yearly?
                </Chip>
              ) : null}
            </div>
            <div className="flex items-center justify-between gap-2">
              <Text variant="dim">
                Next {formatShortDate(suggestion.due_on)}
              </Text>
              <div className="flex items-center gap-1">
                <Button
                  variant="text"
                  size="sm"
                  disabled={adding === suggestion.payee_match_key}
                  onClick={() => void run(suggestion, onDismiss)}
                  aria-label={`Not a bill: ${suggestion.name}`}
                >
                  Not a bill
                </Button>
                <Button
                  variant="text"
                  size="sm"
                  loading={adding === suggestion.payee_match_key}
                  onClick={() => void run(suggestion, onAdd)}
                  aria-label={`Track ${suggestion.name}`}
                >
                  Track
                </Button>
              </div>
            </div>
            {failed === suggestion.payee_match_key ? (
              <Text variant="muted" role="alert" tone="danger">
                That didn't save. Try again.
              </Text>
            ) : null}
          </li>
        ))}
      </ul>
    </Card>
  );
}
