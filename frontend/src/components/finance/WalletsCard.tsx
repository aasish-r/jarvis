import { useState } from "react";
import {
  Button,
  Card,
  Field,
  Input,
  Modal,
  SectionLabel,
  Text,
} from "../../ui";
import { formatInr, minorToRupeeInput, parseRupeeInput } from "../../lib/money";
import type { FinanceWallet, FinanceWallets } from "../../types/finance";

interface Props {
  /** Absent until read, and null when the read isn't shipped. */
  wallets?: FinanceWallets | null;
  /** Saves the stated balance through the account PATCH. */
  onSetBalance(accountId: string, balanceMinor: number): Promise<void>;
}

function walletTitle(wallet: FinanceWallet): string {
  return wallet.last4 ? `${wallet.name} ••${wallet.last4}` : wallet.name;
}

/**
 * Each live wallet (Amazon Pay, FASTag): what it spent this month and its
 * balance once the owner states one. Wallets are held beside the month, never
 * part of Available.
 */
export function WalletsCard({ wallets, onSetBalance }: Props) {
  const [editing, setEditing] = useState<FinanceWallet | null>(null);
  const [value, setValue] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!wallets || wallets.wallets.length === 0) return null;

  function open(wallet: FinanceWallet) {
    setError(null);
    setValue(
      wallet.balance_minor === null
        ? ""
        : minorToRupeeInput(wallet.balance_minor),
    );
    setEditing(wallet);
  }

  async function save() {
    if (!editing) return;
    const minor = parseRupeeInput(value);
    if (minor === null) {
      setError("Enter a valid balance in rupees.");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      await onSetBalance(editing.account_id, minor);
      setEditing(null);
    } catch (err) {
      console.error("Wallet balance save failed", err);
      setError("That balance didn't save. Try again.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Card data-testid="money-wallets" padding="sm" className="space-y-3">
      <SectionLabel>Wallets</SectionLabel>
      {wallets.wallets.map((wallet) => (
        <div
          key={wallet.account_id}
          className="flex items-baseline justify-between gap-3"
          data-testid={`money-wallet-${wallet.account_id}`}
        >
          <div className="min-w-0">
            <Text variant="body" className="block break-words">
              {walletTitle(wallet)}
            </Text>
            <Text variant="muted" className="block" data-testid="wallet-spent">
              {`${formatInr(wallet.spent_this_month_minor)} spent this month`}
            </Text>
          </div>
          {wallet.balance_minor === null ? (
            <Button
              variant="text"
              size="sm"
              onClick={() => open(wallet)}
              aria-label={`Set balance for ${walletTitle(wallet)}`}
            >
              Set balance
            </Button>
          ) : (
            <button
              type="button"
              className="shrink-0 text-right"
              onClick={() => open(wallet)}
              aria-label={`Correct balance for ${walletTitle(wallet)}`}
            >
              <Text
                variant="body-strong"
                className="font-medium tabular-nums"
                data-testid="wallet-balance"
              >
                {formatInr(wallet.balance_minor)}
              </Text>
            </button>
          )}
        </div>
      ))}
      <Text variant="muted" className="block">
        Not part of Available
      </Text>
      {editing ? (
        <Modal
          open
          onClose={() => setEditing(null)}
          title={`${walletTitle(editing)} balance`}
          footer={
            <>
              <Button variant="ghost" onClick={() => setEditing(null)}>
                Cancel
              </Button>
              <Button loading={saving} onClick={() => void save()}>
                Save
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
            <Field label="Balance" hint="In rupees." htmlFor="wallet-balance">
              <Input
                id="wallet-balance"
                inputMode="decimal"
                value={value}
                onChange={(event) => setValue(event.target.value)}
              />
            </Field>
          </div>
        </Modal>
      ) : null}
    </Card>
  );
}
