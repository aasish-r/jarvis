import { useState } from "react";
import { valueLine } from "../components/finance/billValue";
import { formatInr, formatShortDate } from "../lib/money";
import type {
  FinanceRenewalAnswer,
  FinanceRenewalPayload,
} from "../types/finance";
import { Button, Divider, Heading, SectionLabel, Text } from "../ui";
import type { ViewComponentProps } from "./registry";
import { useViewActions } from "./ViewActionsContext";

export type { FinanceRenewalPayload } from "../types/finance";

const SETTLED_COPY: Record<FinanceRenewalAnswer, string> = {
  keep: "Kept. I won't ask again until the next renewal.",
  cancel:
    "Stopped tracking it. Remember to cancel with the provider so it doesn't renew.",
  not_now: "Not now. I'll ask again next renewal.",
  never:
    "I won't ask about this Bill again. You can turn it back on in its settings.",
};

/**
 * One Bill about to renew, in the Conversation's side panel: what it cost this
 * cycle, what it gave back, and the four answers as one-tap buttons. A tap is
 * the Pane's `answer` action; the panel then shows the settled state the server
 * renders, and every answer leaves an undoable marker in the thread.
 */
export function FinanceRenewalView({
  payload,
  componentId,
  actions,
}: ViewComponentProps<FinanceRenewalPayload>) {
  const viewActions = useViewActions();
  const [busy, setBusy] = useState<FinanceRenewalAnswer | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { bill } = payload;
  const canAnswer = Boolean(componentId && viewActions && actions?.answer);

  async function answer(choice: FinanceRenewalAnswer) {
    if (!viewActions || !componentId || !actions?.answer) return;
    setBusy(choice);
    setError(null);
    try {
      await viewActions.invokeAction(componentId, "answer", {
        bill_id: bill.id,
        cycle: payload.cycle,
        answer: choice,
      });
    } catch {
      setError("That answer didn't save. Try again, or tell me in chat.");
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="space-y-4" data-testid="finance-renewal-view">
      <div>
        <SectionLabel>
          {payload.answered ? "Answered" : "Worth renewing?"}
        </SectionLabel>
        <div className="mt-1 flex items-baseline justify-between gap-3">
          <Heading variant="section" as="h3" className="min-w-0 truncate">
            {bill.name}
          </Heading>
          <Text
            variant="body-strong"
            className="shrink-0 whitespace-nowrap tabular-nums"
          >
            {formatInr(bill.amount_minor)}
          </Text>
        </div>
        <Text variant="muted" className="mt-0.5 block">
          Renews {formatShortDate(payload.cycle)} ·{" "}
          {bill.recurrence === "yearly" ? "Yearly" : "Monthly"}
        </Text>
      </div>

      {payload.answered ? (
        <Text variant="body" tone="secondary" className="block">
          {payload.answer
            ? SETTLED_COPY[payload.answer]
            : "Answered — it no longer needs a look."}
        </Text>
      ) : (
        <div className="rounded-md bg-note-cream p-3">
          <Text variant="body" className="block">
            Worth renewing?
          </Text>
          <div
            className="mt-2 flex flex-wrap gap-1.5"
            role="group"
            aria-label="Answers"
          >
            {payload.options.map((option) => (
              <Button
                key={option.answer}
                size="sm"
                variant="ghost"
                disabled={!canAnswer || busy !== null}
                loading={busy === option.answer}
                onClick={() => void answer(option.answer)}
              >
                {option.label}
              </Button>
            ))}
          </div>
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

      <section data-testid="finance-renewal-value">
        <SectionLabel>This cycle</SectionLabel>
        <Text variant="body" className="mt-2 block">
          {payload.value
            ? valueLine(payload.value)
            : "Nothing paid or given back yet."}
        </Text>
        {payload.payments.length > 0 ? (
          <ul className="mt-2 space-y-1">
            {payload.payments.map((payment) => (
              <li
                key={payment.id}
                className="flex items-baseline justify-between gap-3"
              >
                <Text variant="muted">
                  {formatShortDate(payment.occurred_on)}
                </Text>
                <Text variant="body" className="tabular-nums">
                  {formatInr(payment.amount_minor)}
                </Text>
              </li>
            ))}
          </ul>
        ) : null}
      </section>
    </div>
  );
}
