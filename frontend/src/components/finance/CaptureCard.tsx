import { Button, Card, Chip, Divider, SectionLabel, Text } from "../../ui";
import { formatRelative } from "../../lib/dates";
import type {
  FinanceMailConnection,
  FinanceReviewCandidate,
} from "../../types/finance";

interface Props {
  connection?: FinanceMailConnection;
  candidates?: FinanceReviewCandidate[];
  loading?: boolean;
  error?: boolean;
  busy?: boolean;
  /** A quiet one-line acknowledgement of the `?gmail=` OAuth callback marker. */
  notice?: string | null;
  onConnect(): void;
  onDisconnect(): void;
  onRetry(): void;
  testId?: string;
}

/**
 * The quiet capture card: the Gmail grant's state and the honest phone story.
 * It is not a second review surface — staged candidates stay in the Review
 * strip above.
 */
export function CaptureCard({
  connection,
  candidates = [],
  loading = false,
  error = false,
  busy = false,
  notice = null,
  onConnect,
  onDisconnect,
  onRetry,
  testId = "finance-capture",
}: Props) {
  const needsReauth =
    connection?.status === "reauth_required" ||
    connection?.status === "revoked";
  const staged =
    candidates.length === 0
      ? "Nothing staged from Gmail right now."
      : candidates.length === 1
        ? "1 staged in Review"
        : `${candidates.length} staged in Review`;

  return (
    <Card data-testid={testId} padding="md">
      <div className="flex items-baseline justify-between gap-3">
        <SectionLabel>Capture</SectionLabel>
        <Text variant="dim">Gmail · phone</Text>
      </div>

      {notice ? (
        <Text variant="muted" className="mt-2 block">
          {notice}
        </Text>
      ) : null}

      <div className="mt-3">
        {loading ? (
          <Text variant="dim">Checking the Gmail connection…</Text>
        ) : error || !connection ? (
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Text variant="muted">Gmail connection didn&apos;t load.</Text>
            <Button size="sm" variant="ghost" onClick={onRetry}>
              Try again
            </Button>
          </div>
        ) : connection.status === "disconnected" ? (
          <>
            <Text variant="body" className="text-text-secondary">
              Connect Gmail to capture bank and card transaction alerts. Jarvis
              reads only the{" "}
              <Text variant="body-strong">{connection.label}</Text> label,
              read-only.
            </Text>
            <Button
              size="sm"
              className="mt-3"
              loading={busy}
              onClick={onConnect}
            >
              Connect Gmail
            </Button>
          </>
        ) : needsReauth ? (
          <>
            <Text variant="body" className="text-text-secondary">
              Gmail needs to be reconnected. Jarvis has paused reading
              transaction alerts until it is.
            </Text>
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <Button size="sm" loading={busy} onClick={onConnect}>
                Reconnect Gmail
              </Button>
              <Button
                size="sm"
                variant="ghost"
                disabled={busy}
                onClick={onDisconnect}
              >
                Disconnect
              </Button>
            </div>
          </>
        ) : (
          <>
            <div className="flex flex-wrap items-center gap-2">
              <Text variant="body-strong">
                {connection.email ?? "Gmail connected"}
              </Text>
              <Chip variant="neutral" size="sm">
                Connected
              </Chip>
            </div>
            <Text variant="dim" className="mt-1 block">
              Label {connection.label} · last sync{" "}
              {formatRelative(connection.last_synced_at)}
            </Text>
            {connection.setup_hint ? (
              <Text variant="muted" className="mt-2 block">
                {connection.setup_hint}
              </Text>
            ) : null}
            {connection.last_error ? (
              <Text variant="dim" className="mt-1 block">
                Last sync needs a look: {connection.last_error}
              </Text>
            ) : null}
            <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
              <Text variant="dim">{staged}</Text>
              <Button
                size="sm"
                variant="ghost"
                loading={busy}
                onClick={onDisconnect}
              >
                Disconnect
              </Button>
            </div>
          </>
        )}
      </div>

      <Divider className="my-3" />

      <div>
        <SectionLabel>From your phone</SectionLabel>
        <Text variant="dim" className="mt-1 block">
          The Android app captures allowlisted bank and UPI notifications on the
          device and sends only those. Staged spends land in this same review
          strip. This page can&apos;t see whether your phone is paired.
        </Text>
      </div>
    </Card>
  );
}
