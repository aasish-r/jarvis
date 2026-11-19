import { useState } from "react";
import {
  Button,
  Card,
  Chip,
  EmptyState,
  Field,
  Input,
  Modal,
  SectionLabel,
  Select,
  Text,
  Toggle,
} from "../../ui";
import { todayLocalIso } from "../../lib/dates";
import {
  formatInr,
  formatShortDate,
  minorToRupeeInput,
  parseRupeeInput,
} from "../../lib/money";
import type {
  FinanceAccount,
  FinanceBill,
  FinanceBillCreate,
  FinanceBillRecurrence,
  FinanceBillUpdate,
} from "../../types/finance";
import { valueLine } from "./billValue";

interface Props {
  bills: FinanceBill[];
  /** The owner's accounts; a Bill can be put on one (a card's fee on its card). */
  accounts?: FinanceAccount[];
  onCreate(body: FinanceBillCreate): Promise<void>;
  onUpdate(id: string, body: FinanceBillUpdate): Promise<void>;
  onDelete(id: string): Promise<void>;
}

interface Draft {
  id?: string;
  name: string;
  amount: string;
  dueOn: string;
  recurrence: FinanceBillRecurrence;
  /** "% off" the Bill gives (10 = 10%); with `benefitPayee` it is the benefit rule. */
  benefitPercent: string;
  benefitPayee: string;
  /** The payee the Bill's paying Expenses carry; blank means none. */
  payee: string;
  /** Account id; "" means no card. */
  accountId: string;
}

/** Declared upcoming charges; they reduce Available before they arrive. */
export function BillsCard({
  bills,
  accounts = [],
  onCreate,
  onUpdate,
  onDelete,
}: Props) {
  const [draft, setDraft] = useState<Draft | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Cards first: a card's fee is the common reason to pick one.
  const accountOptions = [...accounts].sort(
    (a, b) =>
      Number(b.kind === "credit_card") - Number(a.kind === "credit_card"),
  );

  function openCreate() {
    setError(null);
    setDraft({
      name: "",
      amount: "",
      dueOn: todayLocalIso(),
      recurrence: "monthly",
      benefitPercent: "",
      benefitPayee: "",
      payee: "",
      accountId: "",
    });
  }

  function openEdit(bill: FinanceBill) {
    setError(null);
    setDraft({
      id: bill.id,
      name: bill.name,
      amount: minorToRupeeInput(bill.amount_minor),
      dueOn: bill.due_on,
      recurrence: bill.recurrence,
      benefitPercent: bill.benefit_rule
        ? String(Math.round(bill.benefit_rule.rate * 10000) / 100)
        : "",
      benefitPayee: bill.benefit_rule?.payee_match_key ?? "",
      payee: bill.payee_match_key ?? "",
      accountId: bill.account_id ?? "",
    });
  }

  async function handleSave() {
    if (!draft) return;
    const amountMinor = parseRupeeInput(draft.amount);
    if (!draft.name.trim()) {
      setError("Give the Bill a name.");
      return;
    }
    if (amountMinor === null || amountMinor <= 0) {
      setError("Enter a valid amount in rupees.");
      return;
    }
    if (!draft.dueOn) {
      setError("Pick the next due date.");
      return;
    }
    const percent = Number(draft.benefitPercent);
    const payee = draft.benefitPayee.trim();
    const hasBenefit = draft.benefitPercent.trim() !== "" || payee !== "";
    if (hasBenefit && (!(percent > 0 && percent < 90) || !payee)) {
      setError("A benefit needs a percent off (like 10) and where it applies.");
      return;
    }
    const body: FinanceBillCreate = {
      name: draft.name.trim(),
      amount_minor: amountMinor,
      due_on: draft.dueOn,
      recurrence: draft.recurrence,
    };
    const billPayee = draft.payee.trim();
    if (billPayee) body.payee_match_key = billPayee;
    else if (draft.id) body.payee_match_key = null;
    if (draft.accountId) body.account_id = draft.accountId;
    else if (draft.id) body.account_id = null;
    if (hasBenefit) {
      body.benefit_rule = {
        kind: "percent_off",
        rate: percent / 100,
        payee,
      };
    } else if (draft.id) {
      body.benefit_rule = null;
    }
    setSaving(true);
    setError(null);
    try {
      if (draft.id) await onUpdate(draft.id, body);
      else await onCreate(body);
      setDraft(null);
    } catch (err) {
      console.error("Bill save failed", err);
      setError("That Bill didn't save. Try again.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Card data-testid="finance-bills" padding="md">
      <div className="flex items-baseline justify-between gap-3">
        <SectionLabel>Bills</SectionLabel>
        <Button variant="text" size="sm" onClick={openCreate}>
          Add bill
        </Button>
      </div>
      {bills.length === 0 ? (
        <EmptyState className="mt-3">
          Add subscriptions, EMIs or insurance so they are set aside.
        </EmptyState>
      ) : (
        <ul className="mt-3 space-y-2">
          {bills.map((bill) => (
            <li
              key={bill.id}
              data-testid={`finance-bill-${bill.id}`}
              className="flex flex-col gap-1"
            >
              {/* The name owns the first line so the action cluster can never
                  squeeze it; the date + amount sit under it. */}
              <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                <Text variant="body-strong" className="break-words">
                  {bill.name}
                </Text>
                {bill.recurrence !== "none" ? (
                  <Chip variant="outline" micro>
                    {bill.recurrence === "yearly" ? "Yearly" : "Monthly"}
                  </Chip>
                ) : null}
                {bill.paid_on ? (
                  <Chip variant="neutral" micro>
                    Paid {formatShortDate(bill.paid_on)}
                  </Chip>
                ) : null}
                {!bill.is_active ? (
                  <Chip variant="neutral" micro>
                    Paused
                  </Chip>
                ) : null}
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <Text variant="dim">
                  Next {formatShortDate(bill.next_due_on)} ·{" "}
                  {formatInr(bill.amount_minor)}
                </Text>
                {bill.value ? (
                  <Text
                    variant="dim"
                    className="basis-full"
                    data-testid={`finance-bill-value-${bill.id}`}
                  >
                    {valueLine(bill.value)}
                  </Text>
                ) : null}
                {bill.recurrence !== "none" ? (
                  <div className="flex basis-full items-center justify-between gap-3">
                    <Text variant="dim">Ask before it renews</Text>
                    <Toggle
                      checked={bill.renewal_prompt === "on"}
                      onChange={(next) =>
                        void onUpdate(bill.id, {
                          renewal_prompt: next ? "on" : "never",
                        })
                      }
                      label={`Ask before ${bill.name} renews`}
                    />
                  </div>
                ) : null}
                <div className="flex items-center gap-1">
                  <Button
                    variant="text"
                    size="sm"
                    onClick={() => openEdit(bill)}
                    aria-label={`Edit ${bill.name}`}
                  >
                    Edit
                  </Button>
                  <Button
                    variant="text"
                    size="sm"
                    onClick={() =>
                      void onUpdate(bill.id, { is_active: !bill.is_active })
                    }
                    aria-label={`${bill.is_active ? "Pause" : "Resume"} ${bill.name}`}
                  >
                    {bill.is_active ? "Pause" : "Resume"}
                  </Button>
                  <Button
                    variant="danger-text"
                    size="sm"
                    onClick={() => void onDelete(bill.id)}
                    aria-label={`Delete ${bill.name}`}
                  >
                    Delete
                  </Button>
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}

      {draft ? (
        <Modal
          open
          onClose={() => setDraft(null)}
          title={draft.id ? "Edit Bill" : "Add a Bill"}
          footer={
            <>
              <Button variant="ghost" onClick={() => setDraft(null)}>
                Cancel
              </Button>
              <Button loading={saving} onClick={() => void handleSave()}>
                {draft.id ? "Save changes" : "Add Bill"}
              </Button>
            </>
          }
        >
          <div className="space-y-3">
            {error ? (
              <Text variant="muted" role="alert" tone="danger">
                {error}
              </Text>
            ) : null}
            <Field label="Name" htmlFor="finance-bill-name">
              <Input
                id="finance-bill-name"
                placeholder="Netflix, rent, insurance…"
                value={draft.name}
                onChange={(event) =>
                  setDraft({ ...draft, name: event.target.value })
                }
              />
            </Field>
            <Field
              label="Amount"
              hint="In rupees."
              htmlFor="finance-bill-amount"
            >
              <Input
                id="finance-bill-amount"
                inputMode="decimal"
                value={draft.amount}
                onChange={(event) =>
                  setDraft({ ...draft, amount: event.target.value })
                }
              />
            </Field>
            <Field label="Next due" htmlFor="finance-bill-due">
              <Input
                id="finance-bill-due"
                type="date"
                value={draft.dueOn}
                onChange={(event) =>
                  setDraft({ ...draft, dueOn: event.target.value })
                }
              />
            </Field>
            <Field label="Recurrence" htmlFor="finance-bill-recurrence">
              <Select
                id="finance-bill-recurrence"
                value={draft.recurrence}
                onChange={(event) =>
                  setDraft({
                    ...draft,
                    recurrence: event.target.value as FinanceBillRecurrence,
                  })
                }
              >
                <option value="none">One-off</option>
                <option value="monthly">Every month</option>
                <option value="yearly">Every year</option>
              </Select>
            </Field>
            <Field
              label="Payee"
              hint="Optional. Expenses to this payee count as paying the Bill."
              htmlFor="finance-bill-payee"
            >
              <Input
                id="finance-bill-payee"
                placeholder="netflix"
                value={draft.payee}
                onChange={(event) =>
                  setDraft({ ...draft, payee: event.target.value })
                }
              />
            </Field>
            <Field label="Card or account" htmlFor="finance-bill-account">
              <Select
                id="finance-bill-account"
                value={draft.accountId}
                onChange={(event) =>
                  setDraft({ ...draft, accountId: event.target.value })
                }
              >
                <option value="">No card</option>
                {accountOptions.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name}
                  </option>
                ))}
              </Select>
            </Field>
            <Field
              label="Benefit"
              hint="Optional. A card or membership that takes a percent off at a payee; the saving shows in the Bill's ledger."
              htmlFor="finance-bill-benefit-percent"
            >
              <div className="flex items-center gap-2">
                <Input
                  id="finance-bill-benefit-percent"
                  aria-label="Percent off"
                  inputMode="decimal"
                  placeholder="10"
                  className="w-20"
                  value={draft.benefitPercent}
                  onChange={(event) =>
                    setDraft({ ...draft, benefitPercent: event.target.value })
                  }
                />
                <Text variant="body" aria-hidden="true">
                  % off at
                </Text>
                <Input
                  aria-label="Benefit payee"
                  placeholder="Pantaloons"
                  value={draft.benefitPayee}
                  onChange={(event) =>
                    setDraft({ ...draft, benefitPayee: event.target.value })
                  }
                />
              </div>
            </Field>
          </div>
        </Modal>
      ) : null}
    </Card>
  );
}
