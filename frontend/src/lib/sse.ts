import type { ConversationEvent, ViewReference } from "../types/conversation";

/**
 * Parse a single Server-Sent Events frame (the text between blank lines) into a
 * Conversation event. Returns null for unknown or malformed frames.
 */
export function parseSseFrame(frame: string): ConversationEvent | null {
  let eventName = "";
  const dataLines: string[] = [];
  for (const line of frame.split("\n")) {
    if (line.startsWith("event:")) {
      eventName = line.slice("event:".length).trim();
    } else if (line.startsWith("data:")) {
      // Per the SSE spec, multiple data lines join with newlines; strip a single
      // leading space after the colon.
      dataLines.push(line.slice("data:".length).replace(/^\s/, ""));
    }
  }
  if (!eventName) return null;

  let payload: Record<string, unknown> = {};
  const dataLine = dataLines.join("\n");
  if (dataLine) {
    try {
      payload = JSON.parse(dataLine) as Record<string, unknown>;
    } catch {
      return null;
    }
  }

  switch (eventName) {
    case "thinking":
      return { type: "thinking" };
    case "token":
      return { type: "token", text: String(payload.text ?? "") };
    case "reset":
      // The server retracted the streamed reply (e.g. an unbacked success
      // claim); drop what the user has seen so far and stream the retry.
      return { type: "reset" };
    case "view": {
      const view = payload.view as ViewReference | undefined;
      if (!view || typeof view.component_id !== "string") return null;
      return { type: "view", view };
    }
    case "confirmation": {
      const view = payload.view as ViewReference | undefined;
      if (!view || typeof view.component_id !== "string") return null;
      return {
        type: "confirmation",
        view,
        pending_action_id: String(payload.pending_action_id ?? ""),
      };
    }
    case "data_changed": {
      const effects = Array.isArray(payload.effects)
        ? payload.effects.filter(
            (token): token is string => typeof token === "string",
          )
        : [];
      return { type: "data_changed", effects };
    }
    case "done":
      return { type: "done", message_id: String(payload.message_id ?? "") };
    case "error":
      return { type: "error", message: String(payload.message ?? "") };
    default:
      return null;
  }
}
