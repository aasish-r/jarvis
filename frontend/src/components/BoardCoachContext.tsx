import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useState,
  type ReactNode,
} from "react";

/**
 * The client-only board-coach channel (#218 D1).
 *
 * The coach's ambient line is ephemeral by design: it lives in this provider's
 * memory, renders in the coach margin and as a labelled "Coach" bubble in the
 * Conversation, and is never written to the transcript or sent to the model.
 * A refresh loses it, which is the intended lifecycle.
 */
export interface BoardCoachChannel {
  ambientLine: string | null;
  setAmbientLine(line: string | null): void;
  /** "Reply in chat": clear the line, then send a normal user-initiated turn. */
  replyInChat(line: string): Promise<void>;
}

const BoardCoachContext = createContext<BoardCoachChannel | null>(null);

export function BoardCoachProvider({
  children,
  onSend,
}: {
  children: ReactNode;
  /** The Conversation's own send; a reply is an ordinary user turn. */
  onSend(message: string): Promise<void> | void;
}) {
  const [ambientLine, setAmbientLine] = useState<string | null>(null);

  const replyInChat = useCallback(
    async (line: string) => {
      setAmbientLine(null);
      await onSend(line);
    },
    [onSend],
  );

  const value = useMemo(
    () => ({ ambientLine, setAmbientLine, replyInChat }),
    [ambientLine, replyInChat],
  );

  return (
    <BoardCoachContext.Provider value={value}>
      {children}
    </BoardCoachContext.Provider>
  );
}

/** The channel for surfaces that require it (the Conversation bubble). */
// eslint-disable-next-line react-refresh/only-export-components
export function useBoardCoachChannel(): BoardCoachChannel {
  const channel = useContext(BoardCoachContext);
  if (!channel) {
    throw new Error(
      "useBoardCoachChannel must be used within BoardCoachProvider",
    );
  }
  return channel;
}

/**
 * The channel for the board's read hook: a board rendered outside the shell
 * (a static Pane preview, a test) still shows the margin note but has nowhere
 * to put the Conversation bubble, so the channel is optional there.
 */
// eslint-disable-next-line react-refresh/only-export-components
export function useOptionalBoardCoachChannel(): BoardCoachChannel | null {
  return useContext(BoardCoachContext);
}
