import { useState } from "react";
import { EvidenceItems } from "../components/finance/EvidenceItems";
import {
  accountLabel,
  DIRECTION_LABELS,
  feedAmount,
  shareParts,
} from "../components/finance/ledger";
import { formatShortDate, transactionTitle } from "../lib/money";
import type { FinanceReviewPayload } from "../types/finance";
import {
  Button,
  Chip,
  Divider,
  EmptyState,
  Heading,
  SectionLabel,
  Text,
  Toggle,
} from "../ui";
import type { ViewComponentProps } from "./registry";
import { useViewActions } from "./ViewActionsContext";

export type { FinanceReviewPayload } from "../types/finance";

/**
 * One Money question in the Conversation's side panel: the payment (amount,
 * date, account, payee, its current title / Head / type / tags), the question
 * with its answers as one-tap chips, and the email evidence behind it.
 *
 * A tap is the Pane's `answer` action — the same answer the chat gives when the
 * owner says it in words — so it lands on the ledger exactly like an answer on
 * Money, leaves an undoable marker in the thread, and the panel moves on to the
 * next open question the server renders.
 */
export function FinanceReviewView({
  payload,
  componentId,
  actions,
}: ViewComponentProps<FinanceReviewPayload>) {
  const viewActions = useViewActions();
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  // The owner's flip of the toggle, for the row it was flipped on, so moving
  // to another row resets it.
  const [flipped, setFlipped] = useState<{ row: string; on: boolean } | null>(
    null,
  );
  const row = payload.transaction;
  const canAnswer = Boolean(componentId && viewActions && actions?.answer);
  const amount = feedAmount(row);
  const account = payload.account
    ? accountLabel(payload.account)
    : row.account_name;
  const payee = row.counterparty ?? row.merchant;
  const typeLabel =
    DIRECTION_LABELS[row.direction as keyof typeof DIRECTION_LABELS] ??
    row.direction;
  const teachPayee = Boolean(payload.can_teach_payee && payee);
  // A question about what the payee is (alone or with more from the payee)
  // is answered for the payee unless the owner switches it off.
  const payeeQuestion = teachPayee && Boolean(row.payee_question);
  const always =
    teachPayee && (flipped?.row === row.id ? flipped.on : payeeQuestion);
  // "Not yours" / "of ₹<total>" only; the Comment stays off the card.
  const share = shareParts(row).slice(0, 1);
  const meta = [formatShortDate(row.occurred_on), account, row.place, ...share]
    .filter(Boolean)
    .join(" · ");

  async function answer(label: string) {
    if (!viewActions || !componentId || !actions?.answer) return;
    setBusy(label);
    setError(null);
    try {
      await viewActions.invokeAction(componentId, "answer", {
        expense_id: row.id,
        answer: label,
        ...(always || payeeQuestion ? { for_payee: always } : {}),
      });
    } catch {
      setError("That answer didn't save. Try again, or tell me in chat.");
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="space-y-4" data-testid="finance-review-view">
      <div>
        <SectionLabel>
          {payload.answered ? "Answered" : "Needs a look"}
        </SectionLabel>
        <div className="mt-1 flex items-baseline justify-between gap-3">
          <Heading variant="section" as="h3" className="min-w-0 truncate">
            {transactionTitle(row)}
          </Heading>
          <Text
            variant="body-strong"
            tone={
              amount.tone === "invested"
                ? "gold"
                : amount.tone === "unshared"
                  ? "muted"
                  : "primary"
            }
            className="shrink-0 whitespace-nowrap tabular-nums"
          >
            {amount.text}
          </Text>
        </div>
        {meta ? (
          <Text variant="muted" className="mt-0.5 block">
            {meta}
          </Text>
        ) : null}
        <div className="mt-2 flex flex-wrap items-center gap-1.5">
          <Chip variant="outline">{typeLabel}</Chip>
          {row.head_name ? (
            <Chip variant="neutral">{row.head_name}</Chip>
          ) : null}
          {(row.tags ?? []).map((tag) => (
            <Chip key={tag} variant="outline">
              #{tag}
            </Chip>
          ))}
          {payee ? (
            <Text variant="muted" className="min-w-0 break-words">
              {payee}
            </Text>
          ) : null}
        </div>
      </div>

      {payload.answered ? (
        <Text variant="body" tone="secondary" className="block">
          {payload.removed
            ? "Removed with the account — it wasn't yours."
            : "Answered — it no longer needs a look."}
          {payload.open_count === 0
            ? " That's every Money question answered."
            : ""}
        </Text>
      ) : (
        <div className="rounded-md bg-note-cream p-3">
          {payload.question ? (
            <Text variant="body" className="block">
              {payload.question}
            </Text>
          ) : null}
          {payload.asks_account ? (
            <Text variant="muted" className="mt-0.5 block">
              {payload.waiting_count === 1
                ? "1 payment waits on this."
                : `${payload.waiting_count} payments wait on this.`}
            </Text>
          ) : null}
          {payload.options.length > 0 ? (
            <div
              className="mt-2 flex flex-wrap gap-1.5"
              role="group"
              aria-label="Answers"
            >
              {payload.options.map((option) => (
                <Button
                  key={option.label}
                  size="sm"
                  variant="ghost"
                  disabled={!canAnswer || busy !== null}
                  loading={busy === option.label}
                  onClick={() => void answer(option.label)}
                >
                  {option.label}
                </Button>
              ))}
            </div>
          ) : null}
          {teachPayee ? (
            <div className="mt-2 flex items-center justify-between gap-3">
              <div className="min-w-0">
                <Text variant="body" className="block truncate">
                  Always for {payee}
                </Text>
                {payload.payee_waiting_count > 0 ? (
                  <Text variant="dim" className="block">
                    {payload.payee_waiting_count} more from {payee}
                  </Text>
                ) : null}
              </div>
              <Toggle
                checked={always}
                onChange={(next) => setFlipped({ row: row.id, on: next })}
                label={`Always for ${payee}`}
              />
            </div>
          ) : null}
          <Text variant="dim" className="mt-2 block">
            Or tell me in your own words.
          </Text>
          {error ? (
            <Text variant="muted" tone="danger" role="alert" className="block">
              {error}
            </Text>
          ) : null}
        </div>
      )}

      <Divider />

      <section data-testid="finance-review-evidence">
        <SectionLabel>Evidence</SectionLabel>
        <div className="mt-2">
          {payload.evidence.length === 0 ? (
            <EmptyState>Added by hand — no email behind it.</EmptyState>
          ) : (
            <EvidenceItems items={payload.evidence} />
          )}
        </div>
      </section>
    </div>
  );
}
