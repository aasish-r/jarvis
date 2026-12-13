import { createContext, useState } from "react";

/**
 * What follows a finished slot: the finished-slot editor, then the optional
 * focus check-in. The state sits outside the Planner page so the top bar's
 * running-focus chip can finish a session from any route and still hand the
 * owner to the same editor and check-in the Planner shows.
 */
export interface SlotFollowUp {
  finishedBlockId: string | null;
  setFinishedBlockId(id: string | null): void;
  focusCheckinBlockId: string | null;
  setFocusCheckinBlockId(id: string | null): void;
}

export function useSlotFollowUpState(): SlotFollowUp {
  const [finishedBlockId, setFinishedBlockId] = useState<string | null>(null);
  const [focusCheckinBlockId, setFocusCheckinBlockId] = useState<string | null>(
    null,
  );
  return {
    finishedBlockId,
    setFinishedBlockId,
    focusCheckinBlockId,
    setFocusCheckinBlockId,
  };
}

/** Provided by the shell; a page rendered without it keeps its own state. */
export const SlotFollowUpContext = createContext<SlotFollowUp | null>(null);
