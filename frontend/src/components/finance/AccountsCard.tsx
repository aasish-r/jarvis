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
} from "../../ui";
import { formatInr, minorToRupeeInput, parseRupeeInput } from "../../lib/money";
import type {
  FinanceAccount,
  FinanceAccountCreate,
  FinanceAccountKind,
  FinanceAccountUpdate,
} from "../../types/finance";

interface Props {
  accounts: FinanceAccount[];
  onCreate(body: FinanceAccountCreate): Promise<void>;
  /** Any patch confirms a discovered account (the backend clears `discovered`). */
  onUpdate(id: string, body: FinanceAccountUpdate): Promise<void>;
}

const KIND_LABEL: Record<FinanceAccountKind, string> = {
  bank: "Bank",
  credit_card: "Card",
  investment: "Investing",
};

interface Draft {
  id?: string;
  name: string;
  kind: FinanceAccountKind;
  balance: string;
  last4: string;
}

const EMPTY_DRAFT: Draft = {
  name: "",
  kind: "bank",
  balance: "",
  last4: "",
};

/**
 * Bank accounts (money on hand), credit cards (dues) and investment platforms.
 * Jarvis discovers most of them from bank mail; the owner confirms or renames
 * a found one once, or archives it.
 */
export function AccountsCard({ accounts, onCreate, onUpdate }: Props) {
  const [draft, setDraft] = useState<Draft | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function openCreate() {
    setError(null);
    setDraft({ ...EMPTY_DRAFT });
  }

  function openEdit(account: FinanceAccount) {
    setError(null);
    setDraft({
      id: account.id,
      name: account.name,
      kind: account.kind,
      balance: minorToRupeeInput(account.balance_minor),
      last4: account.last4 ?? "",
    });
  }

  async function handleSave() {
    if (!draft) return;
    const balanceMinor = parseRupeeInput(draft.balance || "0");
    if (!draft.name.trim()) {
      setError("Give the account a name.");
      return;
    }
    if (balanceMinor === null) {
      setError("Enter a valid balance in rupees.");
      return;
    }
    const body: FinanceAccountCreate = {
      name: draft.name.trim(),
      kind: draft.kind,
      balance_minor: balanceMinor,
      last4: draft.last4.trim() ? draft.last4.trim() : null,
    };
    setSaving(true);
    setError(null);
    try {
      if (draft.id) {
        await onUpdate(draft.id, body);
      } else {
        await onCreate(body);
      }
      setDraft(null);
    } catch (err) {
      console.error("Account save failed", err);
      setError("That account didn't save. Try again.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Card data-testid="finance-accounts" padding="md">
      <div className="flex items-baseline justify-between gap-3">
        <SectionLabel>Accounts</SectionLabel>
        <Button variant="text" size="sm" onClick={openCreate}>
          Add account
        </Button>
      </div>
      {accounts.length === 0 ? (
        <EmptyState className="mt-3">
          Accounts appear here as Jarvis finds them in your bank mail.
        </EmptyState>
      ) : (
        <ul className="mt-3 space-y-2">
          {accounts.map((account) => (
            <li
              key={account.id}
              className="flex items-center justify-between gap-3"
            >
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  <Text variant="body-strong" className="truncate">
                    {account.name}
                  </Text>
                  <Chip variant="outline" micro>
                    {KIND_LABEL[account.kind] ?? account.kind}
                  </Chip>
                  {account.discovered ? (
                    <Chip variant="gold" micro>
                      Found
                    </Chip>
                  ) : null}
                </div>
                {account.last4 ? (
                  <Text variant="dim">···· {account.last4}</Text>
                ) : null}
              </div>
              <div className="flex flex-wrap items-center justify-end gap-x-2">
                <Text variant="body" className="tabular-nums">
                  {formatInr(account.balance_minor)}
                </Text>
                {account.discovered ? (
                  <Button
                    variant="text"
                    size="sm"
                    onClick={() =>
                      void onUpdate(account.id, { discovered: false })
                    }
                    aria-label={`Confirm ${account.name}`}
                  >
                    Confirm
                  </Button>
                ) : null}
                <Button
                  variant="text"
                  size="sm"
                  onClick={() => openEdit(account)}
                  aria-label={`Edit ${account.name}`}
                >
                  Edit
                </Button>
                <Button
                  variant="text"
                  size="sm"
                  onClick={() =>
                    void onUpdate(account.id, { is_archived: true })
                  }
                  aria-label={`Archive ${account.name}`}
                >
                  Archive
                </Button>
              </div>
            </li>
          ))}
        </ul>
      )}

      {draft ? (
        <Modal
          open
          onClose={() => setDraft(null)}
          title={draft.id ? "Edit account" : "Add an account"}
          footer={
            <>
              <Button variant="ghost" onClick={() => setDraft(null)}>
                Cancel
              </Button>
              <Button loading={saving} onClick={() => void handleSave()}>
                {draft.id ? "Save changes" : "Add account"}
              </Button>
            </>
          }
        >
          <div className="space-y-3">
            {error ? (
              <Text variant="muted" role="alert" className="text-accent-red">
                {error}
              </Text>
            ) : null}
            <Field label="Name" htmlFor="finance-account-name">
              <Input
                id="finance-account-name"
                value={draft.name}
                onChange={(event) =>
                  setDraft({ ...draft, name: event.target.value })
                }
              />
            </Field>
            <Field label="Kind" htmlFor="finance-account-kind">
              <Select
                id="finance-account-kind"
                value={draft.kind}
                onChange={(event) =>
                  setDraft({
                    ...draft,
                    kind: event.target.value as FinanceAccountKind,
                  })
                }
              >
                <option value="bank">Bank (money on hand)</option>
                <option value="credit_card">Credit card (dues)</option>
                <option value="investment">Investment platform</option>
              </Select>
            </Field>
            <Field
              label={draft.kind === "credit_card" ? "Outstanding" : "Balance"}
              hint="In rupees."
              htmlFor="finance-account-balance"
            >
              <Input
                id="finance-account-balance"
                inputMode="decimal"
                value={draft.balance}
                onChange={(event) =>
                  setDraft({ ...draft, balance: event.target.value })
                }
              />
            </Field>
            <Field label="Last 4 (optional)" htmlFor="finance-account-last4">
              <Input
                id="finance-account-last4"
                maxLength={4}
                value={draft.last4}
                onChange={(event) =>
                  setDraft({ ...draft, last4: event.target.value })
                }
              />
            </Field>
          </div>
        </Modal>
      ) : null}
    </Card>
  );
}
