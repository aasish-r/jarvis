import { createContext, useContext } from "react";
import { useConversation } from "../hooks/useConversation";

export type ConversationState = ReturnType<typeof useConversation>;

/**
 * The fields that change on every streamed token. They live in their own
 * context so the shell and the Side Panel do not re-render per token; only the
 * transcript reads them.
 */
export type ConversationStream = Pick<
  ConversationState,
  "pendingUser" | "streamingText" | "thinking" | "error" | "isStreaming"
>;

export type ConversationSpine = Omit<
  ConversationState,
  keyof ConversationStream
>;

export const ConversationSpineContext = createContext<ConversationSpine | null>(
  null,
);

export const ConversationStreamContext =
  createContext<ConversationStream | null>(null);

/** The stable slice: transcript, Panel Set and the writes. No streaming text. */
export function useConversationSpine(): ConversationSpine {
  const conversation = useContext(ConversationSpineContext);
  if (!conversation) {
    throw new Error(
      "useConversationSpine must be used within ConversationSpineProvider",
    );
  }
  return conversation;
}

/**
 * The per-token slice. Falls back to the full spine value, so a host that
 * provides one combined value (a test, a static preview) keeps working.
 */
export function useConversationStream(): ConversationStream {
  const stream = useContext(ConversationStreamContext);
  const spine = useContext(ConversationSpineContext);
  if (stream) return stream;
  if (!spine) {
    throw new Error(
      "useConversationStream must be used within ConversationSpineProvider",
    );
  }
  return spine as unknown as ConversationStream;
}
