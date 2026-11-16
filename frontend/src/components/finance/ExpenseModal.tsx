import { useState } from "react";
import { Button, Modal, Text } from "../../ui";
import type {
  FinanceAccount,
  FinanceHead,
  FinanceTransactionCreate,
} from "../../types/finance";
import { TransactionFields } from "./TransactionFields";
import { draftFrom, payloadFrom, type DraftErrors } from "./transactionDraft";

interface Props {
  open: boolean;
  heads: FinanceHead[];
  accounts: FinanceAccount[];
  onClose(): void;
  onSave(payload: FinanceTransactionCreate): Promise<void>;
}

/**
 * Add one transaction by hand (cash spends, anything email didn't see). Edits
 * happen in the detail drawer, which renders the same fields.
 */
export function ExpenseModal(props: Props) {
  if (!props.open) return null;
  return <ExpenseModalInner {...props} />;
}

function ExpenseModalInner({ heads, accounts, onClose, onSave }: Props) {
  const [draft, setDraft] = useState(() => draftFrom(null));
  const [errors, setErrors] = useState<DraftErrors>({});
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSave() {
    const result = payloadFrom(draft);
    setErrors(result.errors);
    if (!result.payload) return;
    setSaving(true);
    setError(null);
    try {
      await onSave(result.payload);
      onClose();
    } catch (err) {
      console.error("Transaction save failed", err);
      setError("That didn't save. Try again.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal
      open
      onClose={onClose}
      title="Add a transaction"
      size="lg"
      footer={
        <>
          <Button variant="ghost" onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button onClick={() => void handleSave()} loading={saving}>
            Add
          </Button>
        </>
      }
    >
      {error ? (
        <Text
          variant="muted"
          role="alert"
          className="mb-3 block text-accent-red"
        >
          {error}
        </Text>
      ) : null}
      <TransactionFields
        draft={draft}
        onChange={setDraft}
        errors={errors}
        heads={heads}
        accounts={accounts}
        idPrefix="finance-add"
        optionalLabels
      />
    </Modal>
  );
}
