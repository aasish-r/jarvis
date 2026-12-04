import { useState } from "react";
import { Button, Card, Chip, Divider, SectionLabel, Text } from "../../ui";
import {
  balanceDay,
  formatInr,
  formatShortDate,
  untilPaydayLabel,
} from "../../lib/money";
import type {
  FinanceAccount,
  FinanceAccountKind,
  FinanceBillDue,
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
 * The itemised Available answer. One renderer for the `finance.overview` Pane;
 * the Money page opens the same running sum under its top line, so the
 * Assistant and the page can never disagree about what it is made of.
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
        {untilPaydayLabel(overview.window)}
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

/** A bill row's second part: "so far · closes 12 Dec", "about 5 Jan", "paid 3 Dec". */
function billWhen(bill: FinanceBillDue): string {
  if (bill.state === "paid")
    return `paid ${formatShortDate(bill.paid_on ?? null)}`;
  const due = bill.due_approx
    ? `about ${formatShortDate(bill.due_on)}`
    : formatShortDate(bill.due_on);
  if (bill.kind === "card" && bill.state === "running") {
    return `so far · closes ${formatShortDate(bill.closes_on ?? null)} · due ${due}`;
  }
  return due;
}

function SumRow({
  testId,
  label,
  detail,
  value,
  sign,
  strong,
}: {
  testId?: string;
  label: string;
  detail?: string;
  value: number;
  sign?: "+" | "−" | "=";
  strong?: boolean;
}) {
  return (
    <li
      data-testid={testId}
      className="flex items-baseline justify-between gap-4"
    >
      <div className="min-w-0">
        <Text variant={strong ? "body-strong" : "body"}>{label}</Text>
        {detail ? (
          <Text variant="dim" className="mt-0.5 block truncate">
            {detail}
          </Text>
        ) : null}
      </div>
      <Text variant="body-strong" className="whitespace-nowrap tabular-nums">
        {sign ? `${sign} ` : ""}
        {formatInr(value)}
      </Text>
    </li>
  );
}

/** One list of Bills (declared and card): name · when · amount. */
function BillList({
  bills,
  empty,
}: {
  bills: FinanceBillDue[];
  empty: string;
}) {
  if (bills.length === 0) {
    return (
      <Text variant="dim" className="block pl-3">
        {empty}
      </Text>
    );
  }
  return (
    <ul className="space-y-1 pl-3">
      {bills.map((bill) => {
        const paid = bill.state === "paid";
        return (
          <li
            key={bill.id}
            data-testid="finance-bill-row"
            className="flex items-baseline justify-between gap-4"
          >
            <Text variant="muted" tone={paid ? "dim" : "muted"}>
              {bill.name} · {billWhen(bill)}
            </Text>
            <Text
              variant="muted"
              tone={paid ? "dim" : "muted"}
              className={`whitespace-nowrap tabular-nums ${paid ? "line-through" : ""}`}
            >
              {formatInr(bill.amount_minor)}
            </Text>
          </li>
        );
      })}
    </ul>
  );
}

/**
 * The one running sum behind Available: Money in bank + → Bills due before
 * payday − → Planned task costs − → Buffer − → = Until payday → Salary + →
 * Bills due next window − → = After salary. A `paid` bill is listed, never
 * counted. An older payload without `after_salary` shows the first half only.
 */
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
  const afterSalary = overview.after_salary ?? null;
  const bankAccounts = accounts.filter((a) => a.kind === "bank");
  const billsDue = components.bills_due_minor + components.card_dues_minor;

  return (
    <div data-testid="finance-available-breakdown" className={className}>
      <ul className="space-y-3">
        <SumRow
          label="Money in bank"
          value={components.money_on_hand_minor}
          sign="+"
          detail={
            bankAccounts.map((a) => a.name).join(" · ") || "No bank account yet"
          }
        />
        <SumRow label="Bills due before payday" value={billsDue} sign="−" />
        <li>
          <BillList bills={bills} empty="Nothing due before payday" />
        </li>
        <SumRow
          label="Planned task costs"
          value={components.planned_task_costs_minor}
          sign="−"
          detail={
            plannedTasks.map((t) => t.title).join(" · ") || "No dated plans"
          }
        />
        <SumRow
          label="Buffer"
          value={components.buffer_minor}
          sign="−"
          detail="Your floor — never spent"
        />
        <SumRow
          testId="finance-until-payday"
          label={untilPaydayLabel(overview.window)}
          value={overview.available_minor}
          sign="="
          strong
        />
        {afterSalary ? (
          <>
            {afterSalary.salary_minor !== null && afterSalary.salary_landed ? (
              <li data-testid="finance-salary-landed">
                <Text variant="body">Salary</Text>
                <Text variant="dim" className="mt-0.5 block">
                  {formatInr(afterSalary.salary_minor)} landed{" "}
                  {formatShortDate(afterSalary.salary_seen_on)} · already in
                  Money in bank
                </Text>
              </li>
            ) : afterSalary.salary_minor !== null ? (
              <SumRow
                label="Salary"
                value={afterSalary.salary_minor}
                sign="+"
                detail={
                  afterSalary.salary_stated
                    ? "you told me"
                    : `seen ${formatShortDate(afterSalary.salary_seen_on)}`
                }
              />
            ) : (
              <li>
                <Text variant="body">Salary</Text>
                <Text variant="dim" className="mt-0.5 block">
                  not seen yet · tell Jarvis your salary
                </Text>
              </li>
            )}
            <SumRow
              label={`Bills due ${formatShortDate(afterSalary.window.start)} → ${formatShortDate(afterSalary.window.end)}`}
              value={afterSalary.bills_due_minor}
              sign="−"
            />
            <li>
              <BillList
                bills={afterSalary.bills}
                empty="Nothing due in the next window"
              />
            </li>
            {afterSalary.available_minor !== null ? (
              <SumRow
                testId="finance-after-salary"
                label="After salary"
                value={afterSalary.available_minor}
                sign="="
                strong
              />
            ) : (
              <li data-testid="finance-after-salary-waiting">
                <Text variant="body-strong">After salary</Text>
                <Text variant="dim" className="mt-0.5 block">
                  waiting for your first payday
                </Text>
              </li>
            )}
          </>
        ) : null}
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
          {/* Only the accounts Available is made of: a card counts through
              its bills (listed above), never its balance; a wallet, a loan or
              an investment platform is never part of it. */}
          {bankAccounts.map((account) => (
            <Text key={account.id} variant="muted" className="block">
              {accountWhy(account)}
            </Text>
          ))}
          {plannedTasks.map((task) => (
            <Text key={task.task_id} variant="muted" className="block">
              {task.title} · planned {formatInr(task.planned_minor)}
              {task.due_on ? ` · ${formatShortDate(task.due_on)}` : ""}
            </Text>
          ))}
        </div>
      ) : null}
    </div>
  );
}
