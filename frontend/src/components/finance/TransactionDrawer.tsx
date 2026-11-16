import { useState } from "react";
import {
  Button,
  Divider,
  Drawer,
  EmptyState,
  ExternalLink,
  LoadingText,
  SectionLabel,
  Text,
  Toggle,
} from "../../ui";
import { useTransactionEvidence } from "../../hooks/useFinance";

import { transactionTitle } from "../../lib/money";
import type {
  FinanceAccount,
  FinanceEvidence,
  FinanceHead,
  FinanceTransaction,
  FinanceTransactionUpdate,
} from "../../types/finance";
import { payeeOf } from "./ledger";
import { TransactionFields } from "./TransactionFields";
import { draftFrom, payloadFrom, type DraftErrors } from "./transactionDraft";

interface Props {
  transaction: FinanceTransaction | null;
  heads: FinanceHead[];
  accounts: FinanceAccount[];
  /** False once the backend said "always for this payee" isn't there yet. */
  onClose(): void;
  onSave(
    prior: FinanceTransaction,
    body: FinanceTransactionUpdate,
    alwaysForPayee: boolean,
  ): Promise<void>;
  onDelete(transaction: FinanceTransaction): Promise<void>;
}

const EVIDENCE_KIND: Record<FinanceEvidence["kind"], string> = {
  bank_alert: "Bank alert",
  card_alert: "Card alert",
  merchant_receipt: "Receipt",
  investment: "Investment",
  statement: "Statement",
  other: "Other",
};

/** "16 Nov, 9:01 am" in the owner's locale. */
function formatReceived(iso: string): string {
  return new Date(iso).toLocaleString(undefined, {
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
  });
}

/**
 * One transaction in full: every editable field, why Jarvis thinks it (the
 * evidence, never the email body), delete, and "always for this payee", which
 * rides on Save rather than being a second edit flow.
 */
export function TransactionDrawer(props: Props) {
  if (!props.transaction) return null;
  return (
    <DrawerBody
      key={props.transaction.id}
      {...props}
      transaction={props.transaction}
    />
  );
}

function DrawerBody({
  transaction,
  heads,
  accounts,
  onClose,
  onSave,
  onDelete,
}: Props & { transaction: FinanceTransaction }) {
  const [draft, setDraft] = useState(() => draftFrom(transaction));
  const [errors, setErrors] = useState<DraftErrors>({});
  const [always, setAlways] = useState(false);
  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const payee = payeeOf(transaction);

  async function handleSave() {
    const result = payloadFrom(draft);
    setErrors(result.errors);
    if (!result.payload) return;
    setSaving(true);
    setError(null);
    try {
      await onSave(transaction, result.payload, always && Boolean(payee));
      onClose();
    } catch (err) {
      console.error("Transaction save failed", err);
      setError("That didn't save. Try again.");
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete() {
    setDeleting(true);
    setError(null);
    try {
      await onDelete(transaction);
      onClose();
    } catch (err) {
      console.error("Transaction delete failed", err);
      setError("That didn't delete. Try again.");
      setDeleting(false);
    }
  }

  return (
    <Drawer
      open
      onClose={onClose}
      title={transactionTitle(transaction)}
      testId="money-transaction-drawer"
    >
      <div className="space-y-5">
        {error ? (
          <Text variant="muted" role="alert" tone="danger" className="block">
            {error}
          </Text>
        ) : null}

        <TransactionFields
          draft={draft}
          onChange={setDraft}
          errors={errors}
          heads={heads}
          accounts={accounts}
          idPrefix="finance-edit"
        />

        {payee ? (
          <div className="flex items-center justify-between gap-4 rounded-md border border-border-subtle bg-bg-page px-3 py-2">
            <div className="min-w-0">
              <Text variant="body" className="block truncate">
                Always for {payee}
              </Text>
              <Text variant="dim" className="block">
                Save teaches Jarvis this Head, type, title and tags, and fixes
                past rows from them.
              </Text>
            </div>
            <Toggle
              checked={always}
              onChange={setAlways}
              label={`Always for ${payee}`}
            />
          </div>
        ) : null}

        <div className="flex items-center justify-between gap-3">
          <Button
            variant="danger-text"
            size="sm"
            loading={deleting}
            onClick={() => void handleDelete()}
          >
            Delete
          </Button>
          <div className="flex gap-2">
            <Button variant="ghost" onClick={onClose} disabled={saving}>
              Cancel
            </Button>
            <Button loading={saving} onClick={() => void handleSave()}>
              Save
            </Button>
          </div>
        </div>

        <Divider />

        <EvidenceList transactionId={transaction.id} />
      </div>
    </Drawer>
  );
}

function EvidenceList({ transactionId }: { transactionId: string }) {
  const evidence = useTransactionEvidence(transactionId);

  return (
    <section data-testid="money-evidence">
      <SectionLabel>Evidence</SectionLabel>
      <div className="mt-2">
        {evidence.isPending ? (
          <LoadingText>Loading evidence…</LoadingText>
        ) : evidence.isError ? (
          <Text variant="muted" role="alert">
            Evidence didn&apos;t load.
          </Text>
        ) : evidence.data === null ? (
          <EmptyState>Evidence isn&apos;t available yet.</EmptyState>
        ) : evidence.data.length === 0 ? (
          <EmptyState>Added by hand — no email behind it.</EmptyState>
        ) : (
          <ul className="space-y-3">
            {evidence.data.map((item) => (
              <li key={item.id}>
                <Text variant="body" className="block">
                  {item.subject ?? "(no subject)"}
                </Text>
                <Text variant="muted" className="block">
                  {[
                    EVIDENCE_KIND[item.kind] ?? item.kind,
                    item.sender,
                    item.received_at ? formatReceived(item.received_at) : null,
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </Text>
                {item.summary ? (
                  <Text variant="dim" className="block">
                    {item.summary}
                  </Text>
                ) : null}
                {item.url ? (
                  <ExternalLink href={item.url}>Open in Gmail</ExternalLink>
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
