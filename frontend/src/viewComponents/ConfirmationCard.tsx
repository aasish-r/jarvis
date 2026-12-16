import { useState } from "react";
import { Button } from "../ui";
import type { ViewComponentProps } from "./registry";
import { useViewActions } from "./ViewActionsContext";

export interface ConfirmationPayload extends Record<string, unknown> {
  pending_action_id: string;
  capability?: string;
  summary?: string;
  /** Set by the server on a thread reload: how the staged action ended. */
  status?: "pending" | "approved" | "rejected" | "expired";
}

/**
 * The structured confirmation for a destructive Capability. Approval executes
 * the paused action; rejection discards it. Never a natural-language "yes".
 * It is the Assistant's question, so it renders in the Conversation transcript
 * (AssistantConversation), on every route.
 */
export function ConfirmationCard({
  payload,
}: ViewComponentProps<ConfirmationPayload>) {
  const actions = useViewActions();
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const pendingId = payload.pending_action_id;

  async function respond(kind: "approve" | "reject") {
    if (!actions || !pendingId || busy) return;
    setBusy(true);
    setError(null);
    try {
      if (kind === "approve") {
        await actions.approvePending(pendingId);
      } else {
        await actions.rejectPending(pendingId);
      }
      setDone(true);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "That action couldn't be applied.",
      );
      setBusy(false);
    }
  }

  const resolvedLabel =
    payload.status === "approved"
      ? "Approved."
      : payload.status === "rejected"
        ? "Rejected."
        : payload.status === "expired"
          ? "Expired."
          : done
            ? "Handled."
            : null;
  const summary = payload.summary ?? "The Assistant needs your confirmation.";

  // An answered question collapses to one quiet line.
  if (resolvedLabel) {
    return (
      <p data-testid="confirmation-card" className="text-xs text-text-dim">
        {summary} · {resolvedLabel}
      </p>
    );
  }

  return (
    <div
      data-testid="confirmation-card"
      className="rounded-md border border-border-default bg-bg-card px-3 py-3 shadow-sm"
    >
      <p className="text-body-sm text-accent-umber">Confirm</p>
      <p className="mt-1 text-sm text-text-primary">{summary}</p>
      <div className="mt-3 flex items-center gap-2">
        <Button
          type="button"
          size="sm"
          data-testid="confirm-approve"
          onClick={() => void respond("approve")}
          disabled={busy}
        >
          Approve
        </Button>
        <Button
          type="button"
          size="sm"
          variant="ghost"
          data-testid="confirm-reject"
          onClick={() => void respond("reject")}
          disabled={busy}
        >
          Reject
        </Button>
      </div>
      {error && <p className="mt-2 text-xs text-accent-red">{error}</p>}
    </div>
  );
}
