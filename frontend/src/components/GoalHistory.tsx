import type { ReactElement } from "react";

export interface GoalHistoryProps {
  /** The selected goal; its history rolls up every descendant goal. */
  goalId: string;
}

/**
 * The Goals page's **History** section (#554): a Monday-first month calendar of
 * the days something was done for the goal, and beside it the selected day's
 * **Done** list (finished habits and linked tasks, ticked). Reads
 * `getGoalHistory` under `queryKeys.progress.goalHistory(goalId, month)`.
 *
 * Contract stub from #554 T1; T4 implements it with these props unchanged.
 */
export function GoalHistory(props: GoalHistoryProps): ReactElement | null {
  void props;
  return null;
}
