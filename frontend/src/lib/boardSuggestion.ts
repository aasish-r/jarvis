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
 * Each kind names a one-tap board move without inventing content:
 *
 * - `carried` — the card is still in TODAY because yesterday's date is on it;
 *   "Keep it today" re-dates it to the user's today.
 * - `due_today` — a SOMEDAY card whose deadline is today or already past;
 *   "Add to today" puts it on today.
 * - `quick_win` — a small SOMEDAY card; "Add to today" puts it on today.
 * - `due_this_week` — a SOMEDAY card due inside the next seven days; the accept
 *   schedules it on its own due date (`on_date`), not blindly tomorrow.
 *
 * `stale` ("keep it or let it go?") is a question, not an action: a one-tap
 * accept would have to guess the user's answer, so it stays Discuss-only.
 */

import type { BoardSuggestion } from "../api/coaching";

/** The board write an accept performs: one `place` gesture on the named card. */
export interface SuggestionAcceptParams {
  zone: "today" | "this_week";
  /** Present only for `due_this_week`: the day the card is scheduled for. */
  on_date?: string;
}

export interface SuggestionAccept {
  /** The concrete thing the tap does; also the button's visible copy. */
  label: string;
  /** Toast copy once the write lands; the real card title, never the instruction. */
  done(taskTitle: string): string;
  /** The `board_update` parameters besides the task id and the gesture. */
  params: SuggestionAcceptParams;
}

/**
 * The one-tap action a suggestion proposes, or null when the suggestion is a
 * decision for the user to talk through. Never returns an action without a
 * task to act on.
 */
export function suggestionAccept(
  suggestion: BoardSuggestion,
): SuggestionAccept | null {
  switch (suggestion.kind) {
    case "carried":
      return {
        label: "Keep it today",
        done: (title) => `Kept "${title}" on today.`,
        params: { zone: "today" },
      };
    case "due_today":
    case "quick_win":
      return {
        label: "Add to today",
        done: (title) => `Added "${title}" to today.`,
        params: { zone: "today" },
      };
    case "due_this_week":
      // The server always sends the target day; without it there is no honest
      // "this week" date to write, so the card stays Discuss-only.
      if (!suggestion.on_date) return null;
      return {
        label: "Add to this week",
        done: (title) => `Added "${title}" to this week.`,
        params: { zone: "this_week", on_date: suggestion.on_date },
      };
    default:
      return null;
  }
}
