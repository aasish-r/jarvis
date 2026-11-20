import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import {
  Button,
  Divider,
  Drawer,
  EmptyState,
  LoadingText,
  SectionLabel,
  Text,
  Toggle,
} from "../../ui";
import { forgetMemory, restoreMemory } from "../../api/memories";
import { useTransactionEvidence } from "../../hooks/useFinance";
import { useUndoToast } from "../../hooks/useMoneyActions";
import { queryKeys } from "../../lib/queryKeys";

import { transactionTitle } from "../../lib/money";
import type {
  FinanceAccount,
  FinanceHead,
  FinanceRememberedValue,
  FinanceTransaction,
  FinanceTransactionUpdate,
} from "../../types/finance";
import { EvidenceItems } from "./EvidenceItems";
import { payeeOf } from "./ledger";
import { TransactionFields } from "./TransactionFields";
import { ValueLinkRow } from "./ValueLinkRow";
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
  ): Promise<FinanceTransaction | void>;
  onDelete(transaction: FinanceTransaction): Promise<void>;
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
  const [always, setAlways] = useState(Boolean(transaction.payee_question));
  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [remembered, setRemembered] = useState<FinanceRememberedValue | null>(
    transaction.remembered ?? null,
  );
  const queryClient = useQueryClient();
  const undoToast = useUndoToast();
  const payee = payeeOf(transaction);

  function refreshLedger() {
    void queryClient.invalidateQueries({ queryKey: queryKeys.finance.all() });
  }

  async function handleForget() {
    if (!remembered) return;
    const forgotten = remembered;
    try {
      await forgetMemory(forgotten.id);
    } catch (err) {
      console.error("Forget money value failed", err);
      setError("That didn't forget. Try again.");
      return;
    }
    setRemembered(null);
    refreshLedger();
    undoToast({
      message: "Forgot that value.",
      undo: async () => {
        await restoreMemory(forgotten.id);
        setRemembered(forgotten);
        refreshLedger();
      },
    });
  }

  async function handleSave() {
    const result = payloadFrom(draft);
    setErrors(result.errors);
    if (!result.payload) return;
    setSaving(true);
    setError(null);
    try {
      const saved = await onSave(
        transaction,
        result.payload,
        always && Boolean(payee),
      );
      const kept = saved?.remembered ?? null;
      if (kept && kept.text !== remembered?.text) {
        // A new money value came out of the comment: stay open so the receipt
        // (and its ✕) is seen before the drawer goes away.
        setRemembered(kept);
        return;
      }
      setRemembered(kept);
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
          remembered={remembered}
          onForget={() => void handleForget()}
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

        {transaction.direction === "expense" ||
        transaction.direction === "refund" ? (
          <ValueLinkRow transactionId={transaction.id} />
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
          <EvidenceItems items={evidence.data} />
        )}
      </div>
    </section>
  );
}
