import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import {
  useDeleteValueLink,
  useFinanceBills,
  usePutValueLink,
  useValueLink,
} from "../../hooks/useFinance";
import { useUndoToast } from "../../hooks/useMoneyActions";
import { formatInr, parseRupeeInput } from "../../lib/money";
import { queryKeys } from "../../lib/queryKeys";
import { Button, Input, LoadingText, Select, Text } from "../../ui";
import type {
  FinanceValueKind,
  FinanceValueLink,
  FinanceValueLinkSet,
} from "../../types/finance";

interface Props {
  transactionId: string;
}

function summary(link: FinanceValueLink): string {
  return `${link.kind === "earned" ? "Earned" : "Saved"} ${formatInr(link.amount_minor)} with ${link.bill_name}`;
}

function bodyOf(link: FinanceValueLink): FinanceValueLinkSet {
  return {
    bill_id: link.bill_id,
    kind: link.kind,
    amount_minor: link.amount_minor,
    note: link.note,
  };
}

/**
 * "Saved / earned with…" (#520): this Expense saved or earned money thanks to
 * one of the owner's Bills. One manual link per Expense; the Bill's cycle
 * ledger reads it. Picking works like Link-to-task: a short list, one tap, and
 * an undo toast. The Bills list is read only while the picker is open.
 */
export function ValueLinkRow({ transactionId }: Props) {
  const linkQuery = useValueLink(transactionId);
  const putLink = usePutValueLink();
  const deleteLink = useDeleteValueLink();
  const undoToast = useUndoToast();
  const queryClient = useQueryClient();
  const [pickerOpen, setPickerOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const link = linkQuery.data ?? null;

  function refresh() {
    void queryClient.invalidateQueries({ queryKey: queryKeys.finance.all() });
  }

  async function restore(previous: FinanceValueLink | null) {
    if (previous) {
      await putLink.mutateAsync({
        transactionId,
        body: bodyOf(previous),
      });
    } else {
      await deleteLink.mutateAsync(transactionId);
    }
    refresh();
  }

  async function save(body: FinanceValueLinkSet) {
    const previous = link;
    setError(null);
    try {
      const saved = await putLink.mutateAsync({ transactionId, body });
      refresh();
      setPickerOpen(false);
      undoToast({
        message: `${summary(saved)}.`,
        undo: () => restore(previous),
      });
    } catch (err) {
      console.error("Value link save failed", err);
      setError("Couldn't save that. Try again.");
    }
  }

  async function remove() {
    if (!link) return;
    const previous = link;
    setError(null);
    try {
      await deleteLink.mutateAsync(transactionId);
      refresh();
      undoToast({
        message: "Removed the saved / earned link.",
        undo: () => restore(previous),
      });
    } catch (err) {
      console.error("Value link remove failed", err);
      setError("Couldn't remove that. Try again.");
    }
  }

  return (
    <div
      data-testid="value-link-row"
      className="rounded-md border border-border-subtle bg-bg-page px-3 py-2"
    >
      <div className="flex items-center justify-between gap-3">
        <div className="min-w-0">
          <Text variant="body" className="block truncate">
            {link ? summary(link) : "Saved / earned with…"}
          </Text>
          {link ? null : (
            <Text variant="dim" className="block">
              Count a Bill that saved or earned you money on this.
            </Text>
          )}
        </div>
        <div className="flex shrink-0 items-center gap-1">
          {link ? (
            <Button
              variant="text"
              size="sm"
              aria-label="Remove saved / earned link"
              loading={deleteLink.isPending}
              onClick={() => void remove()}
            >
              Remove
            </Button>
          ) : null}
          <Button
            variant="ghost"
            size="sm"
            data-testid="value-link-toggle"
            aria-expanded={pickerOpen}
            onClick={() => setPickerOpen((open) => !open)}
          >
            {pickerOpen ? "Close" : link ? "Change" : "Choose"}
          </Button>
        </div>
      </div>
      {pickerOpen ? (
        <ValueLinkPicker
          initial={link}
          busy={putLink.isPending}
          onPick={(body) => void save(body)}
        />
      ) : null}
      {error ? (
        <Text
          as="p"
          role="alert"
          variant="label"
          className="mt-2 text-accent-red"
        >
          {error}
        </Text>
      ) : null}
    </div>
  );
}

interface PickerProps {
  initial: FinanceValueLink | null;
  busy: boolean;
  onPick: (body: FinanceValueLinkSet) => void;
}

function ValueLinkPicker({ initial, busy, onPick }: PickerProps) {
  const billsQuery = useFinanceBills();
  const [kind, setKind] = useState<FinanceValueKind>(initial?.kind ?? "saved");
  const [amount, setAmount] = useState(
    initial ? String(initial.amount_minor / 100) : "",
  );
  const minor = parseRupeeInput(amount);
  const valid = minor !== null && minor > 0;
  const bills = (billsQuery.data ?? []).filter((bill) => bill.is_active);

  return (
    <div
      data-testid="value-link-picker"
      className="mt-2 rounded-md border border-border-subtle bg-bg-page p-3"
    >
      <div className="flex flex-wrap items-center gap-2">
        <Select
          aria-label="Saved or earned"
          value={kind}
          className="w-28"
          onChange={(event) => setKind(event.target.value as FinanceValueKind)}
        >
          <option value="saved">Saved</option>
          <option value="earned">Earned</option>
        </Select>
        <Text variant="body" aria-hidden="true">
          ₹
        </Text>
        <Input
          aria-label="Amount in rupees"
          inputMode="decimal"
          placeholder="0"
          value={amount}
          className="w-32"
          onChange={(event) => setAmount(event.target.value)}
        />
      </div>
      <div className="mt-3">
        {billsQuery.isLoading ? (
          <LoadingText />
        ) : bills.length === 0 ? (
          <Text variant="muted">Add a Bill in Money settings first.</Text>
        ) : (
          <ul className="space-y-2">
            {bills.map((bill) => (
              <li
                key={bill.id}
                data-testid={`value-bill-${bill.id}`}
                className="flex items-center gap-2"
              >
                <Text variant="body" className="min-w-0 flex-1 truncate">
                  {bill.name}
                </Text>
                <Button
                  variant="ghost"
                  size="sm"
                  aria-label={`Link ${bill.name}`}
                  disabled={!valid || busy}
                  onClick={() =>
                    onPick({
                      bill_id: bill.id,
                      kind,
                      amount_minor: minor as number,
                    })
                  }
                >
                  Link
                </Button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
