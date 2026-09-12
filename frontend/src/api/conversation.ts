import { parseSseFrame } from "../lib/sse";
import type { Conversation, ConversationEvent } from "../types/conversation";
import api from "./client";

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
  message_id?: string;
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
