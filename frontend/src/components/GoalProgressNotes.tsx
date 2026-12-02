import type { ReactElement } from "react";

export interface GoalProgressNotesProps {
  /** The selected goal; the feed includes every descendant goal's notes. */
  goalId: string;
}

/**
 * The Goals page's **Progress notes** section (#554): every progress note of the
 * goal and its descendants, newest first. Progress notes appear only here, never
 * in the History day panel. Reads the same goal-history query as `GoalHistory`.
 *
 * Contract stub from #554 T1; T4 implements it with these props unchanged.
 */
export function GoalProgressNotes(
  props: GoalProgressNotesProps,
): ReactElement | null {
  void props;
  return null;
}
