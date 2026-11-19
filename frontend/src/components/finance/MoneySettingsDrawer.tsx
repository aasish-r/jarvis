import { useEffect, useRef } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { queryKeys } from "../../lib/queryKeys";
import {
  Button,
  Card,
  Drawer,
  EmptyState,
  LoadingText,
  SectionLabel,
  Text,
  useConfirm,
  useToast,
} from "../../ui";
import {
  useArchivedAccounts,
  useCreateAccount,
  useCreateBill,
  useCreateRule,
  useDeleteBill,
  useDismissSuggestedBill,
  useDeleteRule,
  useDisconnectGmail,
  useFinanceAccounts,
  useFinanceBills,
  useFinanceHeads,
  useFinanceSettings,
  useGmailConnection,
  usePayeeRules,
  useSetCasPassword,
  useSetStatementIdentity,
  useSetStatementPassword,
  useUpdateAccount,
  useSuggestedBills,
  useUndismissSuggestedBill,
  useUpdateBill,
  useUpdateFinanceSettings,
} from "../../hooks/useFinance";
import {
  useGmailConnectAction,
  useUndoToast,
} from "../../hooks/useMoneyActions";
import { formatRelative } from "../../lib/dates";
import { formatShortDate } from "../../lib/money";
import type {
  FinanceAccount,
  FinanceGmailConnection,
  FinanceHead,
  FinancePayeeRule,
} from "../../types/finance";
import { AccountsCard } from "./AccountsCard";
import { BillsCard } from "./BillsCard";
import { SuggestedBills } from "./SuggestedBills";
import { CasPasswordCard } from "./CasPasswordCard";
import { StatementIdentityCard } from "./StatementIdentityCard";
import { FinanceSettingsCard } from "./FinanceSettingsCard";
import { DIRECTION_LABELS, gmailReadingLabel } from "./ledger";
import { ReadErrorCard } from "./ReadErrorCard";

interface Props {
  open: boolean;
  /** Scroll this section into view when the drawer opens (the bell's deep link). */
  focus?: "statements";
  onClose(): void;
}

/**
 * Everything that configures Money rather than being Money: the Gmail
 * connection, the CAS statement password, discovered accounts, Bills, payday
 * and buffer, and payee rules.
 * The main screen stays about the money itself.
 */
export function MoneySettingsDrawer({ open, focus, onClose }: Props) {
  if (!open) return null;
  return (
    <Drawer
      open
      onClose={onClose}
      title="Money settings"
      testId="money-settings-drawer"
    >
      <div className="space-y-5">
        <GmailSection />
        <CasSection />
        <StatementSection focused={focus === "statements"} />
        <AccountsSection />
        <BillsSection />
        <PaydaySection />
        <RulesSection />
      </div>
    </Drawer>
  );
}

function GmailSection() {
  const connection = useGmailConnection();
  const { connect: handleConnect, connecting } = useGmailConnectAction();
  const disconnect = useDisconnectGmail();
  const confirm = useConfirm();
  const toast = useToast();

  async function handleDisconnect() {
    const ok = await confirm({
      title: "Disconnect Gmail?",
      message:
        "Jarvis deletes its Gmail access. Transactions already imported stay.",
      confirmLabel: "Disconnect",
      tone: "danger",
    });
    if (!ok) return;
    disconnect.mutate(undefined, {
      onSuccess: () =>
        toast({
          message: "Gmail disconnected.",
          actionLabel: "Reconnect",
          onAction: handleConnect,
        }),
      onError: () =>
        toast({ message: "Gmail didn't disconnect.", tone: "danger" }),
    });
  }

  return (
    <Card data-testid="money-gmail" padding="md">
      <SectionLabel>Gmail</SectionLabel>
      <div className="mt-2">
        {connection.isPending ? (
          <LoadingText>Checking Gmail…</LoadingText>
        ) : connection.isError ? (
          <Text variant="muted" role="alert">
            Gmail status didn&apos;t load.
          </Text>
        ) : connection.data === null ? (
          <EmptyState>Gmail connection isn&apos;t available yet.</EmptyState>
        ) : (
          <GmailState
            connection={connection.data}
            onConnect={handleConnect}
            connecting={connecting}
            onDisconnect={() => void handleDisconnect()}
            disconnecting={disconnect.isPending}
          />
        )}
      </div>
    </Card>
  );
}

function GmailState({
  connection,
  onConnect,
  connecting,
  onDisconnect,
  disconnecting,
}: {
  connection: FinanceGmailConnection;
  onConnect(): void;
  connecting: boolean;
  onDisconnect(): void;
  disconnecting: boolean;
}) {
  if (connection.status === "disconnected") {
    return (
      <div className="space-y-3">
        <Text variant="muted" className="block">
          Jarvis reads bank, card, receipt and investment mail (read-only) and
          books each transaction with a title and a Head.
        </Text>
        <Button size="sm" loading={connecting} onClick={onConnect}>
          Connect Gmail
        </Button>
      </div>
    );
  }

  const backfill = connection.backfill;
  const reading = gmailReadingLabel(connection);
  return (
    <div className="space-y-3">
      <div>
        {connection.email ? (
          <Text variant="body" className="block">
            {connection.email}
          </Text>
        ) : null}
        {connection.status === "reauth_required" ? (
          <Text variant="muted" role="alert" tone="danger" className="block">
            Gmail needs re-consent — new mail isn&apos;t being read.
          </Text>
        ) : (
          <Text variant="muted" className="block">
            {connection.last_synced_at
              ? `Synced ${formatRelative(connection.last_synced_at)}`
              : "Waiting for the first sync"}
            {reading
              ? ` · ${reading}`
              : backfill?.state === "running"
                ? ` · importing, ${backfill.imported} so far`
                : backfill?.state === "done" && backfill.window_start
                  ? ` · history from ${formatShortDate(backfill.window_start)}`
                  : ""}
          </Text>
        )}
      </div>
      <div className="flex flex-wrap gap-2">
        {connection.status === "reauth_required" ? (
          <Button size="sm" loading={connecting} onClick={onConnect}>
            Reconnect Gmail
          </Button>
        ) : null}
        <Button
          size="sm"
          variant="ghost"
          loading={disconnecting}
          onClick={onDisconnect}
        >
          Disconnect
        </Button>
      </div>
    </div>
  );
}

function CasSection() {
  const toast = useToast();
  const settingsQuery = useFinanceSettings();
  const setPassword = useSetCasPassword();
  const settings = settingsQuery.data;
  // An older backend has no CAS fields: no section at all, not a broken one.
  if (!settings?.cas) return null;

  return (
    <CasPasswordCard
      state={settings.cas}
      onSave={async (scope, password) => {
        await setPassword.mutateAsync({ scope, password });
        if (password === null) toast({ message: "CAS password removed." });
      }}
    />
  );
}

function StatementSection({ focused }: { focused: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  const toast = useToast();
  const settingsQuery = useFinanceSettings();
  const setIdentity = useSetStatementIdentity();
  const setPassword = useSetStatementPassword();
  const settings = settingsQuery.data;
  const loaded = Boolean(settings?.statement);
  useEffect(() => {
    // The card renders once the settings load: scroll to it then.
    if (focused && loaded) ref.current?.scrollIntoView?.({ block: "start" });
  }, [focused, loaded]);
  // An older backend has no card statements: no section at all, not a broken one.
  if (!settings?.statement) return null;

  return (
    <div ref={ref} data-testid="money-statements">
      <StatementIdentityCard
        state={settings.statement}
        onSaveIdentity={async (body) => {
          await setIdentity.mutateAsync(body);
          toast({ message: "Statement details saved." });
        }}
        onSavePassword={async (accountId, password) => {
          await setPassword.mutateAsync({ accountId, password });
          toast({ message: "Statement password saved." });
        }}
      />
    </div>
  );
}

function AccountsSection() {
  const toast = useToast();
  const undoToast = useUndoToast();
  const accountsQuery = useFinanceAccounts();
  const createAccount = useCreateAccount();
  const updateAccount = useUpdateAccount();
  const archivedQuery = useArchivedAccounts();
  const queryClient = useQueryClient();
  const archived = archivedQuery.data ?? [];

  async function restoreAccount(account: FinanceAccount) {
    try {
      await updateAccount.mutateAsync({
        id: account.id,
        body: { is_archived: false },
      });
    } catch (err) {
      console.error("Account restore failed", err);
      toast({ message: "That account didn't restore.", tone: "danger" });
      return;
    }
    await queryClient.invalidateQueries({ queryKey: queryKeys.finance.all() });
    toast({ message: `${account.name} restored.` });
  }

  if (accountsQuery.isError) {
    return (
      <ReadErrorCard
        testId="finance-accounts-error"
        label="Accounts"
        message="Accounts didn't load."
        onRetry={() => void accountsQuery.refetch()}
      />
    );
  }

  return (
    <>
      <AccountsCard
        accounts={accountsQuery.data ?? []}
        onCreate={async (body) => {
          const account = await createAccount.mutateAsync(body);
          undoToast({
            // An account cannot be deleted; the reversible action is archiving
            // it, so the toast says what the action does.
            message: "Account added.",
            actionLabel: "Archive",
            undo: () =>
              updateAccount.mutateAsync({
                id: account.id,
                body: { is_archived: true },
              }),
          });
        }}
        onUpdate={async (id, body) => {
          const prior = (accountsQuery.data ?? []).find(
            (account) => account.id === id,
          );
          try {
            await updateAccount.mutateAsync({ id, body });
          } catch (err) {
            console.error("Account update failed", err);
            toast({ message: "That account didn't save.", tone: "danger" });
            throw err;
          }
          if (!prior) return;
          const message = body.is_archived
            ? "Account archived."
            : body.discovered === false && Object.keys(body).length === 1
              ? "Account confirmed."
              : "Account updated.";
          undoToast({
            message,
            undo: () =>
              updateAccount.mutateAsync({
                id,
                body: {
                  name: prior.name,
                  kind: prior.kind,
                  institution: prior.institution,
                  balance_minor: prior.balance_minor,
                  last4: prior.last4,
                  is_archived: prior.is_archived,
                  discovered: prior.discovered,
                },
              }),
          });
        }}
      />
      {archived.length > 0 ? (
        <Card data-testid="finance-archived-accounts" padding="md">
          <SectionLabel>Archived accounts</SectionLabel>
          <ul className="mt-2 space-y-2">
            {archived.map((account) => (
              <li
                key={account.id}
                className="flex items-center justify-between gap-3"
              >
                <Text variant="body" className="min-w-0 break-words">
                  {account.name}
                </Text>
                <Button
                  variant="text"
                  size="sm"
                  aria-label={`Restore ${account.name}`}
                  onClick={() => void restoreAccount(account)}
                >
                  Restore
                </Button>
              </li>
            ))}
          </ul>
        </Card>
      ) : null}
    </>
  );
}

function BillsSection() {
  const undoToast = useUndoToast();
  const billsQuery = useFinanceBills();
  const accountsQuery = useFinanceAccounts();
  const suggestionsQuery = useSuggestedBills();
  const createBill = useCreateBill();
  const updateBill = useUpdateBill();
  const deleteBill = useDeleteBill();
  const dismissSuggestion = useDismissSuggestedBill();
  const undismissSuggestion = useUndismissSuggestedBill();

  if (billsQuery.isError) {
    return (
      <ReadErrorCard
        testId="finance-bills-error"
        label="Bills"
        message="Bills didn't load."
        onRetry={() => void billsQuery.refetch()}
      />
    );
  }

  return (
    <div className="space-y-3">
      <SuggestedBills
        suggestions={suggestionsQuery.data ?? []}
        onDismiss={async (suggestion) => {
          await dismissSuggestion.mutateAsync(suggestion.payee_match_key);
          undoToast({
            message: "Won't suggest it again.",
            undo: () =>
              undismissSuggestion.mutateAsync(suggestion.payee_match_key),
          });
        }}
        onAdd={async (suggestion) => {
          const bill = await createBill.mutateAsync({
            name: suggestion.name,
            amount_minor: suggestion.amount_minor,
            due_on: suggestion.due_on,
            recurrence: suggestion.recurrence,
            payee_match_key: suggestion.payee_match_key,
            head_id: suggestion.head_id,
            account_id: suggestion.account_id ?? null,
          });
          undoToast({
            message: "Bill added.",
            undo: () => deleteBill.mutateAsync(bill.id),
          });
        }}
      />
      <BillsCard
        bills={billsQuery.data ?? []}
        accounts={accountsQuery.data ?? []}
        onCreate={async (body) => {
          const bill = await createBill.mutateAsync(body);
          undoToast({
            message: "Bill added.",
            undo: () => deleteBill.mutateAsync(bill.id),
          });
        }}
        onUpdate={async (id, body) => {
          const prior = (billsQuery.data ?? []).find((bill) => bill.id === id);
          await updateBill.mutateAsync({ id, body });
          if (prior) {
            undoToast({
              message: "Bill updated.",
              undo: () =>
                updateBill.mutateAsync({
                  id,
                  body: {
                    name: prior.name,
                    amount_minor: prior.amount_minor,
                    due_on: prior.due_on,
                    recurrence: prior.recurrence,
                    is_active: prior.is_active,
                    head_id: prior.head_id,
                    account_id: prior.account_id,
                  },
                }),
            });
          }
        }}
        onDelete={async (id) => {
          const prior = (billsQuery.data ?? []).find((bill) => bill.id === id);
          await deleteBill.mutateAsync(id);
          if (prior) {
            undoToast({
              message: "Bill removed.",
              undo: () =>
                createBill.mutateAsync({
                  name: prior.name,
                  amount_minor: prior.amount_minor,
                  due_on: prior.due_on,
                  recurrence: prior.recurrence,
                  is_active: prior.is_active,
                  head_id: prior.head_id,
                  account_id: prior.account_id,
                }),
            });
          }
        }}
      />
    </div>
  );
}

function PaydaySection() {
  const undoToast = useUndoToast();
  const settingsQuery = useFinanceSettings();
  const updateSettings = useUpdateFinanceSettings();

  if (settingsQuery.isError) {
    return (
      <ReadErrorCard
        testId="finance-settings-error"
        label="Payday"
        message="Money settings didn't load."
        onRetry={() => void settingsQuery.refetch()}
      />
    );
  }
  if (!settingsQuery.data) return <LoadingText>Loading settings…</LoadingText>;

  return (
    <FinanceSettingsCard
      settings={settingsQuery.data}
      onSave={async (body) => {
        const prior = settingsQuery.data;
        await updateSettings.mutateAsync(body);
        if (prior) {
          undoToast({
            message: "Money settings saved.",
            undo: () =>
              updateSettings.mutateAsync({
                payday_day: prior.payday_day,
                buffer_minor: prior.buffer_minor,
                home_city: prior.home_city ?? "",
              }),
          });
        }
      }}
    />
  );
}

function ruleSummary(rule: FinancePayeeRule, heads: FinanceHead[]): string {
  const parts: string[] = [];
  if (rule.title) parts.push(`“${rule.title}”`);
  if (rule.head_id) {
    parts.push(
      heads.find((head) => head.id === rule.head_id)?.name ?? "a Head",
    );
  }
  if (rule.direction) parts.push(DIRECTION_LABELS[rule.direction]);
  for (const tag of rule.tags ?? []) parts.push(`#${tag}`);
  return parts.join(" · ") || "No changes";
}

function RulesSection() {
  const toast = useToast();
  const undoToast = useUndoToast();
  const rulesQuery = usePayeeRules();
  const headsQuery = useFinanceHeads();
  const deleteRule = useDeleteRule();
  const createRule = useCreateRule();

  // Not on this backend yet: no section at all, not an empty one.
  if (rulesQuery.data === null) return null;
  if (rulesQuery.isError) {
    return (
      <ReadErrorCard
        testId="finance-rules-error"
        label="Payee rules"
        message="Payee rules didn't load."
        onRetry={() => void rulesQuery.refetch()}
      />
    );
  }
  const rules = rulesQuery.data ?? [];
  const heads = headsQuery.data ?? [];

  async function handleDelete(rule: FinancePayeeRule) {
    try {
      await deleteRule.mutateAsync(rule.id);
    } catch (err) {
      console.error("Rule delete failed", err);
      toast({ message: "That rule didn't delete.", tone: "danger" });
      return;
    }
    undoToast({
      message: `Rule for ${rule.label} removed.`,
      undo: () =>
        createRule.mutateAsync({
          match_key: rule.match_key,
          label: rule.label,
          head_id: rule.head_id,
          direction: rule.direction,
          tags: rule.tags,
          title: rule.title,
        }),
    });
  }

  return (
    <Card data-testid="money-rules" padding="md">
      <SectionLabel>Payee rules</SectionLabel>
      {rulesQuery.isPending ? (
        <LoadingText className="mt-2">Loading rules…</LoadingText>
      ) : rules.length === 0 ? (
        <EmptyState className="mt-2">
          Turn on “Always for this payee” when you correct a transaction, and
          the rule lands here.
        </EmptyState>
      ) : (
        <ul className="mt-2 space-y-2">
          {rules.map((rule) => (
            <li
              key={rule.id}
              className="flex items-center justify-between gap-3"
            >
              <div className="min-w-0">
                <Text variant="body" className="block truncate">
                  {rule.label}
                </Text>
                <Text variant="dim" className="block truncate">
                  {ruleSummary(rule, heads)}
                </Text>
              </div>
              <Button
                variant="text"
                size="sm"
                aria-label={`Delete rule for ${rule.label}`}
                onClick={() => void handleDelete(rule)}
              >
                Delete
              </Button>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
