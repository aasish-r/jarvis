import { useState } from "react";
import { Button, Card, Chip, SectionLabel, Select, Text } from "../../ui";
import { formatInr, formatShortDate } from "../../lib/money";
import type {
  FinanceHead,
  FinanceReviewCandidate,
  FinanceTransaction,
} from "../../types/finance";
import { needsReview } from "../../types/finance";

interface Props {
  transactions: FinanceTransaction[];
  candidates?: FinanceReviewCandidate[];
  heads: FinanceHead[];
  onAssign: (transaction: FinanceTransaction, headId: string) => void;
  onAcceptCandidate: (
    candidate: FinanceReviewCandidate,
    headId: string | null,
  ) => void;
  onIgnoreCandidate: (candidate: FinanceReviewCandidate) => void;
  busyId?: string | null;
  candidateBusyId?: string | null;
}

const SOURCE_LABELS: Record<string, string> = {
  gmail: "Gmail",
  phone: "Phone",
  sms: "SMS",
};

function sourceLabel(source: string): string {
  return SOURCE_LABELS[source] ?? source;
}

/**
 * The review strip: staged capture candidates (Gmail now, phone later) and
 * captured or unsorted expenses get one row each. Accepting a candidate is one
 * action with an optional Head override; an already-sorted row keeps its Head
 * selected so Keep is enabled immediately. The row's evidence stays visible.
 * It is absent when nothing needs the owner.
 */
export function ReviewStrip({
  transactions,
  candidates = [],
  heads,
  onAssign,
  onAcceptCandidate,
  onIgnoreCandidate,
  busyId,
  candidateBusyId,
}: Props) {
  const [selected, setSelected] = useState<Record<string, string>>({});
  const [selectedCandidateHead, setSelectedCandidateHead] = useState<
    Record<string, string>
  >({});
  const rows = transactions.filter(needsReview);

  if (rows.length === 0 && candidates.length === 0) return null;

  return (
    <Card data-testid="finance-review" padding="md">
      <div className="flex items-baseline justify-between gap-3">
        <SectionLabel>Review</SectionLabel>
        <Text variant="dim">{rows.length + candidates.length} to look at</Text>
      </div>

      {candidates.length > 0 ? (
        <ul className="mt-3 space-y-3">
          {candidates.map((candidate) => {
            const merchant = candidate.merchant ?? "Unrecognised alert";
            const choice =
              selectedCandidateHead[candidate.id] ??
              candidate.suggested_head_id ??
              "";
            const busy = candidateBusyId === candidate.id;
            return (
              <li
                key={candidate.id}
                data-testid={`finance-review-candidate-${candidate.id}`}
                className="rounded-md border border-border-subtle bg-bg-page px-3 py-2"
              >
                <div className="flex flex-wrap items-start gap-2">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-baseline gap-2">
                      <Text variant="body-strong" className="truncate">
                        {merchant}
                      </Text>
                      {candidate.amount_minor !== null ? (
                        <Text variant="body" className="tabular-nums">
                          {formatInr(candidate.amount_minor)}
                        </Text>
                      ) : null}
                      <Chip variant="outline" size="sm">
                        {sourceLabel(candidate.source)}
                      </Chip>
                      {candidate.direction &&
                      candidate.direction !== "expense" ? (
                        <Chip variant="neutral" size="sm">
                          {candidate.direction}
                        </Chip>
                      ) : null}
                    </div>
                    <div className="mt-1 flex flex-wrap items-center gap-2">
                      {candidate.suggested_head_name ? (
                        <Chip variant="gold" size="sm">
                          Suggested: {candidate.suggested_head_name}
                        </Chip>
                      ) : (
                        <Text variant="dim">No Head suggested</Text>
                      )}
                      {candidate.occurred_on ? (
                        <Text variant="dim">
                          {formatShortDate(candidate.occurred_on)}
                        </Text>
                      ) : null}
                      {candidate.account_last4 ? (
                        <Text variant="dim">····{candidate.account_last4}</Text>
                      ) : null}
                    </div>
                    {candidate.sender || candidate.subject ? (
                      <Text variant="dim" className="mt-1 block truncate">
                        {[candidate.sender, candidate.subject]
                          .filter(Boolean)
                          .join(" · ")}
                      </Text>
                    ) : null}
                  </div>

                  <Select
                    aria-label={`Head for ${merchant}`}
                    className="w-36"
                    value={choice}
                    onChange={(event) =>
                      setSelectedCandidateHead((current) => ({
                        ...current,
                        [candidate.id]: event.target.value,
                      }))
                    }
                  >
                    <option value="">
                      {candidate.suggested_head_id
                        ? "Suggested Head"
                        : "Choose a Head"}
                    </option>
                    {candidate.suggested_head_id &&
                    !heads.some(
                      (head) => head.id === candidate.suggested_head_id,
                    ) ? (
                      <option value={candidate.suggested_head_id}>
                        {candidate.suggested_head_name ?? "Suggested Head"}
                      </option>
                    ) : null}
                    {heads.map((head) => (
                      <option key={head.id} value={head.id}>
                        {head.name}
                      </option>
                    ))}
                  </Select>
                  <Button
                    size="sm"
                    loading={busy}
                    disabled={busy}
                    onClick={() => onAcceptCandidate(candidate, choice || null)}
                  >
                    Accept
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    disabled={busy}
                    onClick={() => onIgnoreCandidate(candidate)}
                  >
                    Ignore
                  </Button>
                </div>
              </li>
            );
          })}
        </ul>
      ) : null}

      {rows.length > 0 ? (
        <ul className="mt-3 space-y-3">
          {rows.map((transaction) => {
            // An already-sorted row keeps its Head selected, so Keep is the
            // one-action accept the review ticket describes. The placeholder is
            // only for rows that truly have no Head.
            const choice =
              selected[transaction.id] ?? transaction.head_id ?? "";
            const merchant = transaction.merchant ?? "Unknown payee";
            return (
              <li
                key={transaction.id}
                data-testid={`finance-review-${transaction.id}`}
                className="flex flex-wrap items-center gap-2 rounded-md border border-border-subtle bg-bg-page px-3 py-2"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex items-baseline gap-2">
                    <Text variant="body-strong" className="truncate">
                      {merchant}
                    </Text>
                    <Text variant="body" className="tabular-nums">
                      {formatInr(transaction.my_share_minor)}
                    </Text>
                  </div>
                  <div className="mt-0.5 flex items-center gap-2">
                    <Chip variant="neutral">
                      {transaction.status === "needs_review"
                        ? "Needs review"
                        : "Not sorted"}
                    </Chip>
                    <Text variant="dim">
                      {formatShortDate(transaction.occurred_on)} ·{" "}
                      {transaction.source}
                    </Text>
                  </div>
                </div>
                <Select
                  aria-label={`Head for ${merchant}`}
                  className="w-36"
                  value={choice}
                  onChange={(event) =>
                    setSelected((current) => ({
                      ...current,
                      [transaction.id]: event.target.value,
                    }))
                  }
                >
                  <option value="">Choose a Head</option>
                  {transaction.head_id &&
                  !heads.some((head) => head.id === transaction.head_id) ? (
                    <option value={transaction.head_id}>
                      {transaction.head_name ?? "Current Head"}
                    </option>
                  ) : null}
                  {heads.map((head) => (
                    <option key={head.id} value={head.id}>
                      {head.name}
                    </option>
                  ))}
                </Select>
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={!choice || busyId === transaction.id}
                  loading={busyId === transaction.id}
                  onClick={() => onAssign(transaction, choice)}
                >
                  Keep
                </Button>
              </li>
            );
          })}
        </ul>
      ) : null}
    </Card>
  );
}
