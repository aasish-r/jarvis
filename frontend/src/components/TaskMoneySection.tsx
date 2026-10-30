import { useState } from "react";
import {
  useFinanceOverview,
  useFinanceTaskBudget,
  useFinanceTransactions,
  usePutTaskBudget,
  useUpdateExpense,
} from "../hooks/useFinance";
import {
  formatInr,
  formatShortDate,
  minorToRupeeInput,
  parseRupeeInput,
} from "../lib/money";
import {
  Button,
  Card,
  Field,
  Input,
  LoadingText,
  SectionLabel,
  Text,
  useToast,
} from "../ui";
import type { FinanceLinkedExpense } from "../types/finance";

/** Statuses whose Planned cost is still counted in Available (backend: OPEN_TASK_STATUSES). */
const OPEN_STATUSES = new Set([
  "pending_review",
  "confirmed",
  "scheduled",
  "in_progress",
]);

interface Props {
  taskId: string;
  taskStatus: string;
  /** Whether the task carries a date; only dated, open plans count in Available. */
  hasDate: boolean;
  /** The task's scheduled/due date, for the payday-window copy. */
  taskDate?: string | null;
}

function payeeName(expense: FinanceLinkedExpense): string {
  return expense.merchant?.trim() || "Expense";
}

function varianceLabel(variance: number): string {
  if (variance > 0) return `${formatInr(variance)} over`;
  if (variance < 0) return `${formatInr(-variance)} under`;
  return "On plan";
}

/**
 * The task's money, read from the finance-owned task budget (#329).
 *
 * Tasks carry no money columns: Planned cost lives in `finance_task_budgets`
 * behind `GET|PUT /api/finance/tasks/{task_id}/budget`, Actual is the finance
 * domain's derived sum of linked expenses at My share, and the variance is
 * computed server-side. This section only renders that read and writes the
 * plan; unlinking a linked expense is the ordinary transaction patch.
 */
export function TaskMoneySection({
  taskId,
  taskStatus,
  hasDate,
  taskDate = null,
}: Props) {
  const budgetQuery = useFinanceTaskBudget(taskId);
  const overviewQuery = useFinanceOverview();
  const putBudget = usePutTaskBudget();
  const updateExpense = useUpdateExpense();
  const toast = useToast();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [editError, setEditError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [unlinkingId, setUnlinkingId] = useState<string | null>(null);
  const [pickerOpen, setPickerOpen] = useState(false);

  const budget = budgetQuery.data;
  const open = OPEN_STATUSES.has(taskStatus);

  function openEditor() {
    if (!budget) return;
    setDraft(
      budget.planned_minor === null
        ? ""
        : minorToRupeeInput(budget.planned_minor),
    );
    setEditError(null);
    setEditing(true);
  }

  function closeEditor() {
    setEditing(false);
    setEditError(null);
  }

  function changeDraft(value: string) {
    setDraft(value);
    if (editError) setEditError(null);
  }

  async function savePlanned() {
    const minor = parseRupeeInput(draft);
    if (minor === null) {
      setEditError("Enter an amount like 2,400.");
      return;
    }
    try {
      await putBudget.mutateAsync({ taskId, plannedMinor: minor });
      setEditing(false);
      setEditError(null);
    } catch {
      setEditError("Couldn't save the planned cost. Try again.");
    }
  }

  async function clearPlanned() {
    try {
      await putBudget.mutateAsync({ taskId, plannedMinor: null });
      setEditing(false);
      setEditError(null);
    } catch {
      setEditError("Couldn't clear the planned cost. Try again.");
    }
  }

  async function unlink(expenseId: string) {
    setActionError(null);
    setUnlinkingId(expenseId);
    const expense = budget?.linked_expenses.find((row) => row.id === expenseId);
    try {
      // The finance task link is a transaction field; clearing it is the
      // ordinary expense patch, not a second task-budget endpoint. My share is
      // sent defensively so an older backend cannot reset a split.
      await updateExpense.mutateAsync({
        id: expenseId,
        body: {
          task_id: null,
          my_share_minor: expense?.my_share_minor,
        },
      });
      toast({
        message: "Expense unlinked.",
        actionLabel: "Undo",
        onAction: () =>
          void updateExpense.mutateAsync({
            id: expenseId,
            body: {
              task_id: taskId,
              my_share_minor: expense?.my_share_minor,
            },
          }),
      });
    } catch {
      setActionError("Couldn't unlink that expense. Try again.");
    } finally {
      setUnlinkingId(null);
    }
  }

  if (budgetQuery.isLoading) {
    return (
      <Card variant="subtle" padding="sm" data-testid="task-money-loading">
        <SectionLabel>Money</SectionLabel>
        <LoadingText />
      </Card>
    );
  }

  if (budgetQuery.isError || !budget) {
    return (
      <Card variant="subtle" padding="sm" data-testid="task-money">
        <SectionLabel>Money</SectionLabel>
        <Text as="p" role="alert" variant="muted" className="mt-2">
          Couldn't load this task's money.
        </Text>
        <Button
          variant="ghost"
          size="sm"
          className="mt-2"
          onClick={() => void budgetQuery.refetch()}
        >
          Retry
        </Button>
      </Card>
    );
  }

  const planned = budget.planned_minor;
  const linkedCount = budget.linked_expenses.length;
  const empty = planned === null && linkedCount === 0;
  const windowEnd = overviewQuery.data?.window.end ?? null;
  const beyondWindow = Boolean(taskDate && windowEnd && taskDate > windowEnd);
  const currency = budget.currency ?? "INR";
  const countedCopy =
    planned === null
      ? null
      : !open
        ? "Task is closed"
        : !hasDate
          ? "Counted in Available once dated"
          : beyondWindow
            ? "Not counted yet — after the next payday"
            : "Counted in Available until done";

  const editor = (
    <div className="mt-3 rounded-md border border-border-subtle bg-bg-page p-3">
      <Field
        label="Planned cost"
        htmlFor={`planned-cost-${taskId}`}
        hint={
          beyondWindow
            ? "This date is outside the payday window; it will count once it falls inside."
            : "Set aside in Available until the task is done."
        }
        error={editError}
      >
        <div className="flex items-center gap-2">
          <Text variant="body" aria-hidden="true">
            ₹
          </Text>
          <Input
            id={`planned-cost-${taskId}`}
            aria-label="Planned cost in rupees"
            inputMode="decimal"
            autoFocus
            placeholder="0"
            value={draft}
            className="w-40"
            onChange={(event) => changeDraft(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                event.preventDefault();
                void savePlanned();
              }
              if (event.key === "Escape") closeEditor();
            }}
          />
        </div>
      </Field>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <Button
          size="sm"
          onClick={() => void savePlanned()}
          loading={putBudget.isPending}
          disabled={parseRupeeInput(draft) === null}
        >
          Save
        </Button>
        {planned !== null ? (
          <Button
            size="sm"
            variant="ghost"
            onClick={() => void clearPlanned()}
            disabled={putBudget.isPending}
          >
            Clear
          </Button>
        ) : null}
        <Button size="sm" variant="text" onClick={closeEditor}>
          Cancel
        </Button>
      </div>
    </div>
  );

  return (
    <Card variant="subtle" padding="sm" data-testid="task-money">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <SectionLabel>Money</SectionLabel>
        <Text variant="dim">
          {currency}
          {countedCopy ? ` · ${countedCopy}` : ""}
        </Text>
      </div>

      {empty ? (
        <div className="mt-2">
          <Text as="p" variant="muted">
            No money on this task yet.
          </Text>
          <Button
            variant="text"
            size="sm"
            className="mt-1"
            data-testid="set-planned-cost"
            onClick={openEditor}
          >
            Set planned cost
          </Button>
        </div>
      ) : (
        <div
          className={`mt-3 grid gap-3 ${planned === null ? "grid-cols-2" : "grid-cols-3"}`}
        >
          <div>
            <SectionLabel>Planned</SectionLabel>
            {planned === null ? (
              <Button
                variant="text"
                size="sm"
                data-testid="set-planned-cost"
                onClick={openEditor}
              >
                Set planned cost
              </Button>
            ) : (
              <div className="flex items-baseline gap-2">
                <Text variant="body-strong" className="tabular-nums">
                  {formatInr(planned)}
                </Text>
                <Button
                  variant="text"
                  size="sm"
                  aria-label="Edit planned cost"
                  onClick={openEditor}
                >
                  Edit
                </Button>
              </div>
            )}
            <Text variant="muted" className="mt-0.5 block">
              {open ? "Set aside" : "No longer counted"}
            </Text>
          </div>

          <div>
            <SectionLabel>Actual</SectionLabel>
            <Text variant="body-strong" className="tabular-nums">
              {formatInr(budget.actual_minor)}
            </Text>
            <Text variant="muted" className="mt-0.5 block">
              {linkedCount === 0
                ? "Nothing linked yet"
                : `From ${linkedCount} linked expense${linkedCount === 1 ? "" : "s"}`}
            </Text>
          </div>

          {planned !== null && budget.variance_minor !== null ? (
            <div data-testid="task-money-variance">
              <SectionLabel>Variation</SectionLabel>
              <Text
                variant="body-strong"
                className={
                  budget.variance_minor > 0
                    ? "tabular-nums text-accent-red"
                    : "tabular-nums"
                }
              >
                {varianceLabel(budget.variance_minor)}
              </Text>
              <Text variant="muted" className="mt-0.5 block">
                Of {formatInr(planned)} planned
              </Text>
            </div>
          ) : null}
        </div>
      )}

      {editing ? editor : null}

      {linkedCount > 0 ? (
        <div className="mt-3 border-t border-border-subtle pt-3">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <SectionLabel>Linked expenses</SectionLabel>
            <Text variant="dim">Counted at your share</Text>
          </div>
          <ul className="mt-2 space-y-2">
            {budget.linked_expenses.map((expense) => (
              <li
                key={expense.id}
                data-testid={`linked-expense-${expense.id}`}
                className="flex items-center gap-2"
              >
                <div className="min-w-0 flex-1">
                  <Text variant="body" className="block truncate">
                    {payeeName(expense)}
                  </Text>
                  <Text variant="muted" className="block">
                    {formatShortDate(expense.occurred_on)} ·{" "}
                    {expense.direction === "refund" ? "refund" : "expense"}
                  </Text>
                </div>
                <Text variant="body" className="tabular-nums">
                  {expense.direction === "refund" ? "−" : ""}
                  {formatInr(expense.my_share_minor)}
                </Text>
                <Button
                  variant="text"
                  size="sm"
                  aria-label={`Unlink ${payeeName(expense)}`}
                  loading={unlinkingId === expense.id}
                  disabled={unlinkingId !== null && unlinkingId !== expense.id}
                  onClick={() => void unlink(expense.id)}
                >
                  Unlink
                </Button>
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      <div className="mt-3">
        <Button
          variant="ghost"
          size="sm"
          data-testid="link-expense"
          aria-expanded={pickerOpen}
          onClick={() => setPickerOpen((current) => !current)}
        >
          {pickerOpen ? "Close" : "Link an expense"}
        </Button>
        {pickerOpen ? (
          <LinkExpensePicker
            taskId={taskId}
            linkedIds={new Set(budget.linked_expenses.map((row) => row.id))}
            onClose={() => setPickerOpen(false)}
          />
        ) : null}
      </div>

      {actionError ? (
        <Text
          as="p"
          role="alert"
          variant="label"
          className="mt-2 text-accent-red"
        >
          {actionError}
        </Text>
      ) : null}
    </Card>
  );
}

interface PickerProps {
  taskId: string;
  linkedIds: Set<string>;
  onClose: () => void;
}

/**
 * Link an existing, unlinked expense to this task. Mounted only while open so
 * the recent-expenses read is not paid for every task the owner opens.
 */
function LinkExpensePicker({ taskId, linkedIds, onClose }: PickerProps) {
  const listQuery = useFinanceTransactions({ limit: 25 });
  const updateExpense = useUpdateExpense();
  const toast = useToast();
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const candidates = (listQuery.data?.transactions ?? []).filter(
    (transaction) =>
      transaction.task_id === null && !linkedIds.has(transaction.id),
  );

  async function link(transactionId: string) {
    const candidate = listQuery.data?.transactions.find(
      (transaction) => transaction.id === transactionId,
    );
    setError(null);
    setBusyId(transactionId);
    try {
      await updateExpense.mutateAsync({
        id: transactionId,
        body: {
          task_id: taskId,
          my_share_minor: candidate?.my_share_minor,
        },
      });
      toast({
        message: "Expense linked.",
        actionLabel: "Undo",
        onAction: () =>
          void updateExpense.mutateAsync({
            id: transactionId,
            body: {
              task_id: null,
              my_share_minor: candidate?.my_share_minor,
            },
          }),
      });
      onClose();
    } catch {
      setError("Couldn't link that expense. Try again.");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div
      data-testid="finance-link-picker"
      className="mt-2 rounded-md border border-border-subtle bg-bg-page p-3"
    >
      {listQuery.isLoading ? (
        <LoadingText />
      ) : candidates.length === 0 ? (
        <Text variant="muted">No unlinked expenses to link.</Text>
      ) : (
        <ul className="space-y-2">
          {candidates.map((transaction) => (
            <li
              key={transaction.id}
              data-testid={`link-candidate-${transaction.id}`}
              className="flex items-center gap-2"
            >
              <div className="min-w-0 flex-1">
                <Text variant="body" className="block truncate">
                  {transaction.merchant?.trim() || "Expense"}
                </Text>
                <Text variant="muted" className="block">
                  {formatShortDate(transaction.occurred_on)}
                </Text>
              </div>
              <Text variant="body" className="tabular-nums">
                {formatInr(transaction.my_share_minor)}
              </Text>
              <Button
                variant="ghost"
                size="sm"
                aria-label={`Link ${transaction.merchant?.trim() || "expense"}`}
                loading={busyId === transaction.id}
                disabled={busyId !== null && busyId !== transaction.id}
                onClick={() => void link(transaction.id)}
              >
                Link
              </Button>
            </li>
          ))}
        </ul>
      )}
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
