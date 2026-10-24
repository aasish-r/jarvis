import type { BoardCard } from "../types/whiteboard";
import { lifeAreaLabel } from "./lifeArea";

/**
 * The parked-card search and paging both SOMEDAY surfaces share: the board's
 * in-place zone search (desktop and phone) and the backlog drawer. Keeping the
 * predicate and the page step here means the two can never disagree about what
 * "matches" or how much "Load more" reveals.
 */

/** How many parked cards each in-place "Load more" step reveals. */
export const BACKLOG_PAGE_SIZE = 5;

/**
 * One parked card against an already-normalised needle (trimmed, lower-case).
 * Title, reference (`T-xxxx`) and life-area label all match, case-insensitively.
 */
export function matchesBacklogQuery(card: BoardCard, needle: string): boolean {
  return [card.title, card.reference, lifeAreaLabel(card.life_area)].some(
    (value) => value.toLowerCase().includes(needle),
  );
}

/**
 * Filter parked cards by a raw search query. An empty query returns the list
 * unchanged (a copy, so callers can treat the result as their working list).
 */
export function filterBacklog(
  cards: readonly BoardCard[],
  query: string,
): BoardCard[] {
  const needle = query.trim().toLowerCase();
  if (!needle) return [...cards];
  return cards.filter((card) => matchesBacklogQuery(card, needle));
}

export interface BacklogPage {
  /** The cards to render now. */
  visible: BoardCard[];
  /** How many cards stay hidden behind "Load more". */
  remaining: number;
}

/**
 * The in-place page window for a filtered backlog. `loaded` is the absolute
 * number of cards revealed so far, not a page index, so a shrinking list can
 * never leave a gap or skip a card.
 */
export function backlogPage(
  cards: readonly BoardCard[],
  loaded: number,
): BacklogPage {
  const visible = cards.slice(0, Math.max(0, loaded));
  return { visible, remaining: Math.max(0, cards.length - visible.length) };
}

/** The label for the in-place "Load more" control, e.g. `Load 5 more · 12 left`. */
export function backlogLoadMoreLabel(remaining: number): string {
  const step = Math.min(BACKLOG_PAGE_SIZE, Math.max(0, remaining));
  return `Load ${step} more · ${remaining} left`;
}
