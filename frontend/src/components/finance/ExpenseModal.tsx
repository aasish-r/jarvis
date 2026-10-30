import { useState } from "react";
import { Button, Field, Input, Modal, Select, Text, Toggle } from "../../ui";
import { todayLocalIso } from "../../lib/dates";
import { minorToRupeeInput, parseRupeeInput } from "../../lib/money";
import type {
  FinanceAccount,
  FinanceHead,
  FinanceTransaction,
  FinanceTransactionCreate,
  FinanceTransactionUpdate,
} from "../../types/finance";

interface Props {
  open: boolean;
  mode: "create" | "edit";
  initial?: FinanceTransaction | null;
  heads: FinanceHead[];
  accounts: FinanceAccount[];
  onClose(): void;
  onSave(
    payload: FinanceTransactionCreate | FinanceTransactionUpdate,
  ): Promise<void>;
}

const NEW_HEAD = "__new";

/** Create/edit one expense: total paid, My share, Head, One-off, note, date. */
export function ExpenseModal(props: Props) {
  if (!props.open) return null;
  return <ExpenseModalInner {...props} />;
}

function ExpenseModalInner({
  mode,
  initial,
  heads,
  accounts,
  onClose,
  onSave,
}: Props) {
  const [paid, setPaid] = useState(
    initial ? minorToRupeeInput(initial.amount_minor) : "",
  );
  const [share, setShare] = useState(
    initial && initial.my_share_minor !== initial.amount_minor
      ? minorToRupeeInput(initial.my_share_minor)
      : "",
  );
  const [headId, setHeadId] = useState(initial?.head_id ?? "");
  const [newHead, setNewHead] = useState("");
  const [merchant, setMerchant] = useState(initial?.merchant ?? "");
  const [note, setNote] = useState(initial?.note ?? "");
  const [date, setDate] = useState(initial?.occurred_on ?? todayLocalIso());
  const [accountId, setAccountId] = useState(initial?.account_id ?? "");
  const [oneOff, setOneOff] = useState(initial?.one_off ?? false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});

  function validate(
    paidMinor: number | null,
    shareMinor: number | null,
  ): Record<string, string> {
    const errors: Record<string, string> = {};
    if (paidMinor === null || paidMinor <= 0)
      errors.paid = "Enter the total paid in rupees.";
    if (shareMinor !== null && paidMinor !== null && shareMinor > paidMinor)
      errors.share = "My share can't be more than the total paid.";
    if (share !== "" && shareMinor === null)
      errors.share = "Enter My share in rupees.";
    if (!date) errors.date = "Pick a date.";
    if (headId === NEW_HEAD && !newHead.trim())
      errors.head = "Name the new Head.";
    return errors;
  }

  async function handleSave() {
    const paidMinor = parseRupeeInput(paid);
    const shareMinor = share.trim() ? parseRupeeInput(share) : null;
    const errors = validate(paidMinor, shareMinor);
    setFieldErrors(errors);
    if (Object.keys(errors).length > 0 || paidMinor === null) return;

    const payload: FinanceTransactionCreate = {
      amount_minor: paidMinor,
      // Blank means the whole amount (the field hint says so). Sending it
      // explicitly matters on edit: a partial patch that omitted My share
      // would keep the old split and silently mis-state a changed total.
      my_share_minor: shareMinor ?? paidMinor,
      occurred_on: date,
      one_off: oneOff,
      merchant: merchant.trim() || null,
      note: note.trim() || null,
      account_id: accountId || null,
      head_id: headId && headId !== NEW_HEAD ? headId : null,
      head: headId === NEW_HEAD ? newHead.trim() : null,
    };

    setSaving(true);
    setError(null);
    try {
      await onSave(payload);
      onClose();
    } catch (err) {
      console.error("Expense save failed", err);
      setError("That expense didn't save. Try again.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal
      open
      onClose={onClose}
      title={mode === "create" ? "Add an expense" : "Edit expense"}
      size="lg"
      footer={
        <>
          <Button variant="ghost" onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button onClick={() => void handleSave()} loading={saving}>
            {mode === "create" ? "Add expense" : "Save changes"}
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        {error ? (
          <Text variant="muted" role="alert" className="text-accent-red">
            {error}
          </Text>
        ) : null}

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field
            label="You paid"
            error={fieldErrors.paid}
            htmlFor="finance-paid"
          >
            <Input
              id="finance-paid"
              inputMode="decimal"
              placeholder="2400"
              value={paid}
              onChange={(event) => setPaid(event.target.value)}
            />
          </Field>
          <Field
            label="My share (optional)"
            error={fieldErrors.share}
            hint="Only this counts in spending. Blank means the whole amount."
            htmlFor="finance-share"
          >
            <Input
              id="finance-share"
              inputMode="decimal"
              placeholder="Same as paid"
              value={share}
              onChange={(event) => setShare(event.target.value)}
            />
          </Field>
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label="Head" error={fieldErrors.head} htmlFor="finance-head">
            <Select
              id="finance-head"
              value={headId}
              onChange={(event) => setHeadId(event.target.value)}
            >
              <option value="">Not sorted yet</option>
              {heads.map((head) => (
                <option key={head.id} value={head.id}>
                  {head.name}
                </option>
              ))}
              <option value={NEW_HEAD}>New Head…</option>
            </Select>
          </Field>
          <Field label="Date" error={fieldErrors.date} htmlFor="finance-date">
            <Input
              id="finance-date"
              type="date"
              value={date}
              onChange={(event) => setDate(event.target.value)}
            />
          </Field>
        </div>

        {headId === NEW_HEAD ? (
          <Field label="New Head name" htmlFor="finance-new-head">
            <Input
              id="finance-new-head"
              placeholder="Fuel, Groceries, Car service…"
              value={newHead}
              onChange={(event) => setNewHead(event.target.value)}
            />
          </Field>
        ) : null}

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label="Paid to (optional)" htmlFor="finance-merchant">
            <Input
              id="finance-merchant"
              placeholder="HP Petrol"
              value={merchant}
              onChange={(event) => setMerchant(event.target.value)}
            />
          </Field>
          <Field label="Account (optional)" htmlFor="finance-account">
            <Select
              id="finance-account"
              value={accountId}
              onChange={(event) => setAccountId(event.target.value)}
            >
              <option value="">Not linked</option>
              {accounts.map((account) => (
                <option key={account.id} value={account.id}>
                  {account.name}
                </option>
              ))}
            </Select>
          </Field>
        </div>

        <Field label="Note (optional)" htmlFor="finance-note">
          <Input
            id="finance-note"
            placeholder="₹4,000 to come back"
            value={note}
            onChange={(event) => setNote(event.target.value)}
          />
        </Field>

        <div className="flex items-center justify-between gap-4 rounded-md border border-border-subtle bg-bg-page px-3 py-2">
          <div>
            <Text variant="body">One-off</Text>
            <Text variant="dim">
              Irregular or large spends; regular trends leave it out.
            </Text>
          </div>
          <Toggle
            checked={oneOff}
            onChange={setOneOff}
            label="Mark this expense as one-off"
          />
        </div>
      </div>
    </Modal>
  );
}
