import { parseSseFrame } from "../lib/sse";
import type {
  Conversation,
  ConversationEvent,
  InvokeActionResult,
  ViewReference,
} from "../types/conversation";
import api, { awaitReconciled } from "./client";

export async function getConversation(): Promise<Conversation> {
  const res = await api.get<Conversation>("/conversation");
  return res.data;
}

export async function clearConversation(): Promise<Conversation> {
  const res = await api.post<Conversation>("/conversation/clear");
  return res.data;
}

export interface PendingActionResolution {
  status: string;
  /** Null when nothing was posted (an answer from the Journal margin). */
  message_id?: string | null;
  views?: ViewReference[];
}

export async function approvePendingAction(
  pendingId: string,
): Promise<PendingActionResolution> {
  const res = await api.post<PendingActionResolution>(
    `/conversation/pending-actions/${pendingId}/approve`,
  );
  return res.data;
}

export async function rejectPendingAction(
  pendingId: string,
): Promise<PendingActionResolution> {
  const res = await api.post<PendingActionResolution>(
    `/conversation/pending-actions/${pendingId}/reject`,
  );
  return res.data;
}

export async function undoAction(
  actionId: string,
): Promise<PendingActionResolution> {
  const res = await api.post<PendingActionResolution>(
    `/conversation/actions/${actionId}/undo`,
  );
  return res.data;
}

/**
 * Invoke a View Component action's allowlisted Capability. The backend resolves
 * the component + action against its allowlist, validates params, and routes
 * through the same trust spine as an assistant tool call.
 */
export async function invokeAction(
  componentId: string,
  actionId: string,
  params: Record<string, unknown>,
): Promise<InvokeActionResult> {
  const res = await api.post<InvokeActionResult>(
    "/conversation/actions/invoke",
    {
      component_id: componentId,
      action_id: actionId,
      params,
    },
  );
  return awaitReconciled(res);
}

/**
 * Seed an assistant turn that renders the session-resolution Pane for a slot.
 * The focus-check-in notification deep-links to `/` with `slot_id`; this starts
 * the check-in as a conversation instead of a route.
 */
export async function seedSessionResolution(
  slotId: string,
): Promise<InvokeActionResult> {
  const res = await api.post<InvokeActionResult>(
    "/conversation/session-resolution",
    {
      slot_id: slotId,
    },
  );
  return res.data;
}

/**
 * Open a coaching check-back (#179): the server appends the coach's persisted
 * question to the active conversation. User-initiated by definition — the bell
 * only pulls — and idempotent per check-back.
 */
export async function seedCoachingCheckBack(
  suggestionId: string,
): Promise<PendingActionResolution> {
  const res = await api.post<PendingActionResolution>(
    `/conversation/coaching/check-backs/${suggestionId}/seed`,
  );
  // The seed route declares no effect token: the Conversation cache is
  // client-owned. Refresh the keys the bell used to invalidate by hand.
  return awaitReconciled(res, [
    { resource: "conversation" },
    { resource: "suggestions" },
  ]);
}

/**
 * Open a bell suggestion as a review in the Conversation: the server appends an
 * assistant turn whose View Reference renders the `suggestions.review` Pane, so
 * the user can talk the staged suggestion through before approve/dismiss.
 * Idempotent while the review is the last assistant message; the Conversation
 * cache is client-owned, so `useConversation.startSuggestionReview` refreshes it
 * and replaces the Panel Set with the returned views.
 */
export async function seedSuggestionReview(
  suggestionId: string,
): Promise<InvokeActionResult> {
  const res = await api.post<InvokeActionResult>(
    `/conversation/suggestions/${suggestionId}/open`,
  );
  return res.data;
}

/**
 * Open a Money "Needs a look" row in the Conversation: the server seeds the
 * same `finance.review` Pane a bell Money item opens (idempotent while it is
 * the Pane on screen). 404 when the row is gone, 409 when it no longer waits.
 */
export async function seedMoneyReview(
  transactionId: string,
): Promise<InvokeActionResult> {
  const res = await api.post<InvokeActionResult>(
    `/conversation/finance/transactions/${transactionId}/review`,
  );
  return res.data;
}

/**
 * POST a turn and consume the SSE response. `fetch` is used rather than the
 * axios client because we need to set the Authorization header while reading a
 * streamed body, which EventSource cannot do.
 */
export async function streamTurn(
  message: string,
  onEvent: (event: ConversationEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const token = localStorage.getItem("jarvis_token");
  const res = await fetch("/api/conversation/turn", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({ message }),
    signal,
  });
  if (!res.ok || !res.body) {
    throw new Error(`Conversation turn failed (${res.status})`);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let boundary = buffer.indexOf("\n\n");
    while (boundary !== -1) {
      const frame = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      const event = parseSseFrame(frame);
      if (event) onEvent(event);
      boundary = buffer.indexOf("\n\n");
    }
  }
}
