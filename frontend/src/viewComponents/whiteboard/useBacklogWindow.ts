import { useEffect, useRef, useState } from "react";
import type { BoardCard } from "../../types/whiteboard";
import {
  BACKLOG_PAGE_SIZE,
  backlogPage,
  filterBacklog,
} from "../../lib/backlogFilter";

/**
 * The in-place paging THIS WEEK and SOMEDAY share (plus SOMEDAY's search and
 * the phone backlog). The full ordered list always comes from the one board
 * read; this only narrows what is drawn. The query resets the page, and a
 * shrinking zone snaps the page back too so a card moving out can never leave
 * the window past the end.
 *
 * `enabled = false` for a surface that draws the whole zone (a non-paged canvas
 * column, a phone list with no Load more): the hook must still be called, but
 * its filter, page and reset effect would be dead work there.
 */
export function useBacklogWindow(cards: BoardCard[], enabled = true) {
  const [query, setQuery] = useState("");
  const [loaded, setLoaded] = useState(BACKLOG_PAGE_SIZE);
  const lastCount = useRef(cards.length);

  useEffect(() => {
    if (!enabled) return;
    const shrank = cards.length < lastCount.current;
    lastCount.current = cards.length;
    if (shrank) {
      // Paging is derived from the new list length, not an event.
      setLoaded(BACKLOG_PAGE_SIZE);
    }
  }, [enabled, cards.length]);

  const filtered = enabled ? filterBacklog(cards, query) : cards;
  const { visible, remaining } = enabled
    ? backlogPage(filtered, loaded)
    : { visible: cards, remaining: 0 };

  return {
    query,
    searching: enabled && query.trim().length > 0,
    visible,
    remaining,
    search(next: string) {
      setQuery(next);
      setLoaded(BACKLOG_PAGE_SIZE);
    },
    loadMore() {
      setLoaded((count) =>
        Math.min(filtered.length, count + BACKLOG_PAGE_SIZE),
      );
    },
  };
}
