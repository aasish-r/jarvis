/**
 * What accepting a board coach suggestion actually does (#222, round 4).
 *
 * A suggestion always names a card that already exists on the board; accepting
 * it is therefore a board gesture on that card, never a `tasks.create`. The
 * old accept path fed the coach's instruction sentence ("Decide whether 'X'
 * still belongs today") into `tasks.create`, so every tap appended a junk card
 * and the underlying suggestion was never resolved; the same suggestion came
 * back on the next observe and the coach looked like it kept suggesting more.
 *
 * Two kinds name a one-tap board action without inventing content:
 *
 * - `carried` — the card is still in TODAY because yesterday's date is on it;
 *   "Keep it today" re-dates it to the user's today.
 * - `quick_win` — a small SOMEDAY card; "Add to today" puts it on today.
 *
 * `stale` ("keep it or let it go?") and `overcommitted` ("what actually
 * fits?") are questions, not actions: a one-tap accept would have to guess the
 * user's answer, so they stay Discuss-only.
 */

import type { BoardSuggestion } from "../api/coaching";

/** The single board write a one-tap accept performs. */
export type SuggestionAcceptAction = "place_today";

export interface SuggestionAccept {
  action: SuggestionAcceptAction;
  /** The concrete thing the tap does; also the button's visible copy. */
  label: string;
  /** Toast copy once the write lands; the real card title, never the instruction. */
  done(taskTitle: string): string;
}

/**
 * The one-tap action a suggestion proposes, or null when the suggestion is a
 * decision for the user to talk through. Never returns an action without a
 * task to act on.
 */
export function suggestionAccept(
  suggestion: BoardSuggestion,
): SuggestionAccept | null {
  if (!suggestion.task_id) return null;
  switch (suggestion.kind) {
    case "carried":
      return {
        action: "place_today",
        label: "Keep it today",
        done: (title) => `Kept "${title}" on today.`,
      };
    case "quick_win":
      return {
        action: "place_today",
        label: "Add to today",
        done: (title) => `Added "${title}" to today.`,
      };
    default:
      return null;
  }
}
