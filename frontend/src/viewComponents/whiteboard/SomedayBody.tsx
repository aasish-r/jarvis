import type { ReactNode } from "react";
import { useBacklogWindow } from "./useBacklogWindow";
import type { BoardCard } from "../../types/whiteboard";
import { Button, Input, SectionLabel, Text } from "../../ui";
import { backlogLoadMoreLabel } from "../../lib/backlogFilter";

/** The one-page-at-a-time step the later row's zones and the phone share. */
export function LoadMore({
  remaining,
  testId,
  onClick,
}: {
  remaining: number;
  testId: string;
  onClick: () => void;
}) {
  return (
    <Button
      variant="ghost"
      size="sm"
      data-testid={testId}
      onClick={onClick}
      className="self-start"
    >
      {backlogLoadMoreLabel(remaining)}
    </Button>
  );
}

/**
 * The SOMEDAY body the canvas zone and the phone share: the in-place search,
 * one page at a time and the quiet no-match line. The query and the page live
 * here, so both surfaces search and page identically; each passes only its own
 * card markup, because a canvas note is sortable and a phone row is not.
 */
export function SomedayZoneBody({
  layout,
  cards,
  onOpenBacklog,
  renderCards,
}: {
  /** `canvas` fills the desktop zone frame; `mobile` is the phone's section. */
  layout: "canvas" | "mobile";
  cards: BoardCard[];
  onOpenBacklog?: () => void;
  renderCards: (cards: BoardCard[]) => ReactNode;
}) {
  const backlog = useBacklogWindow(cards);
  const canvas = layout === "canvas";
  const noMatch = backlog.searching && backlog.visible.length === 0;
  const search = (
    <Input
      type="search"
      aria-label="Search Someday cards"
      placeholder={canvas ? "Search" : "Search parked cards"}
      data-testid="someday-search"
      value={backlog.query}
      onChange={(event) => backlog.search(event.target.value)}
      className={canvas ? "w-36" : undefined}
    />
  );
  const drawerButton = onOpenBacklog ? (
    <Button
      variant={canvas ? "text" : "ghost"}
      size="sm"
      aria-label="Open backlog drawer"
      onClick={onOpenBacklog}
    >
      More
    </Button>
  ) : null;
  const noMatchLine = (
    <Text variant="dim" data-testid="someday-no-match">
      No Someday cards match “{backlog.query.trim()}”.
    </Text>
  );
  const loadMore =
    backlog.remaining > 0 ? (
      <LoadMore
        remaining={backlog.remaining}
        testId="someday-load-more"
        onClick={backlog.loadMore}
      />
    ) : null;

  if (canvas) {
    return (
      <>
        {/* SOMEDAY's search sits on its own line above the notes; only the
            drawer link follows it, and only when the drawer can open. */}
        {drawerButton ? (
          <div className="flex shrink-0 items-center justify-end gap-1">
            <div className="flex items-center gap-1">
              {search}
              {drawerButton}
            </div>
          </div>
        ) : null}
        {cards.length === 0 ? (
          <Text variant="dim">Nothing here.</Text>
        ) : (
          <>
            {renderCards(backlog.visible)}
            {noMatch ? noMatchLine : null}
            {noMatch ? null : loadMore}
          </>
        )}
      </>
    );
  }

  return (
    <section aria-label="Someday" className="flex flex-col gap-2">
      <div className="flex items-center justify-between gap-2">
        <SectionLabel>Someday</SectionLabel>
        {drawerButton}
      </div>
      {cards.length === 0 ? (
        <Text variant="dim">Nothing here.</Text>
      ) : (
        <>
          {search}
          {noMatch ? (
            noMatchLine
          ) : (
            <>
              {renderCards(backlog.visible)}
              {loadMore}
            </>
          )}
        </>
      )}
    </section>
  );
}
