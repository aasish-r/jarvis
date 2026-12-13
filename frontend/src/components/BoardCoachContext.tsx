import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  type ReactNode,
} from "react";

/**
 * The client-only board-coach seam (#218 D1, round 2).
 *
 * The coach's line now lives only in the right-hand CoachMargin; there is no
 * ephemeral Conversation bubble and no ambient state. This channel carries the
 * one thing the board still needs from the Conversation: a normal
 * user-initiated send for the suggestions' Discuss action.
 */
export interface BoardCoachChannel {
  /** Send an ordinary user turn (Discuss); never a coach write. */
  send(message: string): Promise<void>;
}

const BoardCoachContext = createContext<BoardCoachChannel | null>(null);

export function BoardCoachProvider({
  children,
  onSend,
}: {
  children: ReactNode;
  /** The Conversation's own send; Discuss is an ordinary user turn. */
  onSend(message: string): Promise<unknown> | void;
}) {
  const send = useCallback(
    async (message: string) => {
      await onSend(message);
    },
    [onSend],
  );

  const value = useMemo<BoardCoachChannel>(() => ({ send }), [send]);

  return (
    <BoardCoachContext.Provider value={value}>
      {children}
    </BoardCoachContext.Provider>
  );
}

/** The channel for surfaces that require the shell (the board read). */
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
 * (a static Pane preview, a test) has no Conversation to discuss into, so the
 * channel is optional there and the observe read stays off.
 */
// eslint-disable-next-line react-refresh/only-export-components
export function useOptionalBoardCoachChannel(): BoardCoachChannel | null {
  return useContext(BoardCoachContext);
}
