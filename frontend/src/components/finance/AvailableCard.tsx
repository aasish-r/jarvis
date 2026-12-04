import { useState } from "react";
import { Button, Card, Chip, Divider, SectionLabel, Text } from "../../ui";
import {
  balanceDay,
  formatInr,
  formatShortDate,
  windowLabel,
} from "../../lib/money";
import type {
  FinanceAccount,
  FinanceAccountKind,
  FinanceOverview,
} from "../../types/finance";

interface Props {
  overview: FinanceOverview;
  testId?: string;
}

const ACCOUNT_ROLE: Record<FinanceAccountKind, string> = {
  bank: "money in bank",
  credit_card: "card outstanding",
  investment: "invested",
  wallet: "wallet",
  loan: "loan outstanding",
};

/**
 * One account's line under "Why this number": its part of Available and when
 * the bank last stated it. A balance nobody stated is said so, never "₹0".
 */
function accountWhy(account: FinanceAccount): string {
  const role = ACCOUNT_ROLE[account.kind];
  const day = balanceDay(account.balance_as_of);
  if (account.kind === "bank" && day === null && account.balance_minor === 0) {
    return `${account.name} · ${role} not stated yet`;
  }
  const asOf = day ? ` · as of ${formatShortDate(day)}` : "";
  return `${account.name} · ${role} ${formatInr(account.balance_minor)}${asOf}`;
}

/** True when a (possibly older, persisted) payload carries enough to render. */
function canRenderAvailable(overview: FinanceOverview): boolean {
  return Boolean(overview.window && overview.components);
}

/**
 * The itemised Available number. One renderer for the `finance.overview` Pane;
 * the Money page shows the same breakdown inside its one "Available" line,
 * so the Assistant and the page can never disagree about what it is made of.
 */
export function AvailableCard({
  overview,
  testId = "finance-available",
}: Props) {
  if (!canRenderAvailable(overview)) return null;
  const month = overview.month;
  const negative = overview.available_minor < 0;

  return (
    <Card data-testid={testId} padding="lg">
      <SectionLabel className="text-accent-gold">
        Available {windowLabel(overview.window)}
      </SectionLabel>
      <div
        data-testid="finance-available-value"
        className={`mt-1 font-serif text-display tracking-display tabular-nums ${
          negative ? "text-accent-red" : "text-text-primary"
        }`}
      >
        {formatInr(overview.available_minor)}
      </div>
      <Text variant="muted" className="mt-2">
        Money in hand, minus everything already spoken for.
      </Text>

      <AvailableBreakdown overview={overview} className="mt-5" />

      {month ? (
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <Chip variant="gold">{`${formatInr(month.total_minor)} this month`}</Chip>
          {month.one_off_minor > 0 ? (
            <Chip variant="outline">
              {`${formatInr(month.one_off_minor)} one-off`}
            </Chip>
          ) : null}
        </div>
      ) : null}
    </Card>
  );
}

/** The rows behind Available, the payday window, and the "why" detail. */
export function AvailableBreakdown({
  overview,
  className,
}: {
  overview: FinanceOverview;
  className?: string;
}) {
  const [showWhy, setShowWhy] = useState(false);
  // A Pane payload can be an older persisted reference; read the collections
  // defensively so a partial payload renders the number instead of crashing.
  const components = overview.components;
  if (!overview.window || !components) return null;
  const accounts = overview.accounts ?? [];
  const bills = overview.bills ?? [];
  const plannedTasks = overview.planned_tasks ?? [];
  const bankAccounts = accounts.filter((a) => a.kind === "bank");
  const cards = accounts.filter((a) => a.kind === "credit_card");
  const rows = [
    {
      label: "Money in bank",
      value: components.money_on_hand_minor,
      sign: "+" as const,
      detail:
        bankAccounts.map((a) => a.name).join(" · ") || "No bank account yet",
    },
    {
      label: "Card dues",
      value: components.card_dues_minor,
      sign: "−" as const,
      detail: cards.map((a) => a.name).join(" · ") || "No card dues",
    },
    {
      label: "Bills due",
      value: components.bills_due_minor,
      sign: "−" as const,
      detail:
        bills.map((b) => b.name).join(" · ") || "Nothing due in the window",
    },
    {
      label: "Planned task costs",
      value: components.planned_task_costs_minor,
      sign: "−" as const,
      detail: plannedTasks.map((t) => t.title).join(" · ") || "No dated plans",
    },
    {
      label: "Buffer",
      value: components.buffer_minor,
      sign: "−" as const,
      detail: "Your floor — never spent",
    },
  ];

  return (
    <div data-testid="finance-available-breakdown" className={className}>
      <ul className="space-y-3">
        {rows.map((row) => (
          <li
            key={row.label}
            className="flex items-baseline justify-between gap-4"
          >
            <div className="min-w-0">
              <Text variant="body">{row.label}</Text>
              <Text variant="dim" className="mt-0.5 block truncate">
                {row.detail}
              </Text>
            </div>
            <Text
              variant="body-strong"
              className="whitespace-nowrap tabular-nums"
            >
              {row.sign} {formatInr(row.value)}
            </Text>
          </li>
        ))}
      </ul>

      <Divider className="my-4" />

      <div className="flex flex-wrap items-center justify-between gap-2">
        <Text variant="muted">
          Payday window {formatShortDate(overview.window.start)} →{" "}
          {formatShortDate(overview.window.end)}.
        </Text>
        <Button
          variant="text"
          size="sm"
          aria-expanded={showWhy}
          onClick={() => setShowWhy((open) => !open)}
        >
          {showWhy ? "Hide the why" : "Why this number"}
        </Button>
      </div>

      {showWhy ? (
        <div data-testid="finance-why" className="mt-3 space-y-2">
          {/* Only the accounts Available is made of: a wallet, a loan or an
              investment platform is never part of it. */}
          {[...bankAccounts, ...cards].map((account) => (
            <Text key={account.id} variant="muted" className="block">
              {accountWhy(account)}
            </Text>
          ))}
          {bills.map((bill) => (
            <Text key={bill.id} variant="muted" className="block">
              {bill.name} · due {formatShortDate(bill.due_on)} ·{" "}
              {formatInr(bill.amount_minor)}
              {bill.recurrence === "monthly" ? " (monthly)" : ""}
            </Text>
          ))}
          {plannedTasks.map((task) => (
            <Text key={task.task_id} variant="muted" className="block">
              {task.title} · planned {formatInr(task.planned_minor)}
              {task.due_on ? ` · ${formatShortDate(task.due_on)}` : ""}
            </Text>
          ))}
          <Text variant="dim" className="block pt-1">
            Not counted: expected salary or money coming back — neither is in
            hand yet.
          </Text>
        </div>
      ) : null}
    </div>
  );
}
