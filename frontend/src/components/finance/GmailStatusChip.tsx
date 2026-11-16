import { Button, Chip } from "../../ui";
import { formatRelative } from "../../lib/dates";
import type { FinanceGmailConnection } from "../../types/finance";
import { gmailReadingLabel } from "./ledger";

interface Props {
  /** `null` when the Gmail connection isn't on this backend yet: no chip. */
  connection: FinanceGmailConnection | null | undefined;
  onConnect(): void;
  connecting?: boolean;
}

/** The header's quiet Gmail line: synced, importing, or the one action needed. */
export function GmailStatusChip({ connection, onConnect, connecting }: Props) {
  if (!connection) return null;

  if (connection.status === "reauth_required") {
    return (
      <Button
        data-testid="money-gmail-status"
        size="sm"
        variant="gold-outline"
        loading={connecting}
        onClick={onConnect}
      >
        Gmail needs re-consent
      </Button>
    );
  }

  if (connection.status === "disconnected") {
    return (
      <Button
        data-testid="money-gmail-status"
        size="sm"
        variant="ghost"
        loading={connecting}
        onClick={onConnect}
      >
        Connect Gmail
      </Button>
    );
  }

  const label =
    gmailReadingLabel(connection) ??
    (connection.backfill?.state === "running"
      ? `Importing from Gmail · ${connection.backfill.imported} so far`
      : connection.last_synced_at
        ? `Gmail synced ${formatRelative(connection.last_synced_at)}`
        : "Gmail connected");
  return (
    <Chip data-testid="money-gmail-status" variant="neutral" size="md">
      {label}
    </Chip>
  );
}
