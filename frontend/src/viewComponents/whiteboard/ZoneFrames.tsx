import { useEffect, useRef, type ReactNode } from "react";
import {
  type BoardCard,
  type BoardEvidence,
  type BoardZones,
} from "../../types/whiteboard";
import { type QuotaCard } from "../../types/tasks";
import { Button, Text, cn } from "../../ui";
import { WhiteboardCard } from "../WhiteboardCard";
import { EvidenceNotes, QuotaNotes } from "./BoardNotes";
import {
  CROSSED_ONLY_NOTE,
  DAY_ROW_FIRST_SCREEN,
  DAY_ROW_WITH_LATER_ROW,
  LATER_ROW_ID,
  type LaterRow,
  ROW_ONE_ZONES,
  ROW_TWO_ZONES,
  type ZoneDef,
  ZONE_STYLE,
} from "./constants";

export function GhostCard() {
  return (
    <div
      data-testid="whiteboard-ghost-card"
      className="flex flex-col items-center justify-center gap-2 rounded-lg border border-dashed border-border-default bg-bg-page p-6 text-center"
    >
      <Text variant="dim">A card will land here when you add one.</Text>
    </div>
  );
}

/** One quiet prompt and a ghost card: an invitation, never a scold (#218). */
export function EmptyBoard() {
  return (
    <div className="flex min-h-0 flex-1 flex-col justify-center gap-3 p-6">
      <Text variant="prose">
        Nothing on the board yet. One sentence is enough to start.
      </Text>
      <GhostCard />
    </div>
  );
}

export function ZoneFrame({
  zone,
  count,
  dropRef,
  isOver,
  hint,
  children,
}: {
  zone: ZoneDef;
  count: number;
  dropRef?: (node: HTMLElement | null) => void;
  isOver?: boolean;
  /** Overrides the zone's standing hint, e.g. while a note hovers it. */
  hint?: string;
  children: ReactNode;
}) {
  const style = ZONE_STYLE[zone.id];
  return (
    <section
      ref={dropRef}
      aria-label={zone.label}
      data-zone={zone.id}
      className={cn(
        "flex min-h-48 flex-col gap-3 rounded-lg border p-3 transition-colors",
        style.panel,
        isOver && "bg-accent-gold-pale/40",
      )}
    >
      <div className="flex items-baseline justify-between gap-2">
        <div className="flex min-w-0 items-baseline gap-2">
          <span
            aria-hidden="true"
            className={cn(
              "inline-block shrink-0 -rotate-1 whitespace-nowrap rounded-sm px-2 py-0.5 text-xs font-medium ",
              style.tape,
            )}
          >
            {zone.label}
          </span>
          <Text variant="dim" className="hidden truncate xl:inline">
            {hint ?? style.hint}
          </Text>
        </div>
        <div className="flex shrink-0 items-baseline gap-2">
          {zone.id === "crossed_off" && count > 0 ? (
            <Text variant="micro">{count} crossed off</Text>
          ) : null}
        </div>
      </div>
      {/* The zone lists never scroll themselves: a dense day row owns the one
          scroll it needs to keep the fold reachable, and everything below it is
          read with the page scroll. */}
      <div className="flex flex-col gap-2">{children}</div>
    </section>
  );
}

/**
 * The fold over the board's second row. Closed, it is the row's own label, so
 * the hiding is legible: the user can see that THIS WEEK and SOMEDAY are
 * waiting and how much is there, without being shown all of it. Open, it is
 * only the way back: the two panels already say THIS WEEK and SOMEDAY, so
 * repeating the combined heading would be a third label for the same thing.
 *
 * Focus follows the fold control across the open/closed swap, so a keyboard
 * user is never dropped back to the page body when the row expands.
 */
export function LaterRowToggle({
  laterRow,
  onToggle,
  controlsId,
}: {
  laterRow: LaterRow;
  onToggle: () => void;
  controlsId: string;
}) {
  const barRef = useRef<HTMLButtonElement>(null);
  const hideRef = useRef<HTMLButtonElement>(null);
  const wasOpen = useRef(laterRow.open);

  useEffect(() => {
    if (wasOpen.current === laterRow.open) return;
    wasOpen.current = laterRow.open;
    (laterRow.open ? hideRef.current : barRef.current)?.focus();
  }, [laterRow.open]);

  if (laterRow.open) {
    return (
      <div className="flex min-h-11 items-center justify-end gap-2">
        {laterRow.count > 0 ? (
          <Text variant="label">{laterRow.count}</Text>
        ) : null}
        <Button
          ref={hideRef}
          variant="text"
          size="sm"
          className="min-h-11"
          aria-label="Hide this week and Someday"
          aria-expanded="true"
          aria-controls={controlsId}
          onClick={onToggle}
        >
          Hide <span aria-hidden="true">▴</span>
        </Button>
      </div>
    );
  }

  return (
    <Button
      ref={barRef}
      variant="ghost"
      size="sm"
      fullWidth
      className="min-h-11"
      aria-expanded="false"
      onClick={onToggle}
    >
      <span className="flex w-full items-center justify-between gap-2">
        <span>This week &amp; Someday</span>
        <span className="flex items-center gap-1">
          {laterRow.count > 0 ? `${laterRow.count} · ` : ""}
          <span>Show</span>
          <span aria-hidden="true">▾</span>
        </span>
      </span>
    </Button>
  );
}

export function CanvasGrid({
  crossedOnly,
  laterRow,
  onToggleLater,
  rowOne,
  rowTwo,
}: {
  crossedOnly: boolean;
  laterRow: LaterRow;
  onToggleLater: () => void;
  rowOne: ReactNode;
  rowTwo: ReactNode;
}) {
  return (
    <div data-testid="whiteboard-canvas" className="flex flex-1 flex-col gap-3">
      {crossedOnly ? <Text variant="dim">{CROSSED_ONLY_NOTE}</Text> : null}
      {/*
        The day row keeps the first screen (and its fold control reachable): a
        dense Today scrolls inside this one row rather than pushing THIS WEEK &
        SOMEDAY thousands of pixels down the page. Expanded, the row gives the
        later row the screen by shrinking to a few notes. The later row itself is
        content-sized, so it is read with the page scroll, never a boxed viewport
        fraction.
      */}
      <div
        className={cn(
          "flex-1 overflow-y-auto",
          laterRow.open ? DAY_ROW_WITH_LATER_ROW : DAY_ROW_FIRST_SCREEN,
        )}
      >
        <div className="grid min-h-full grid-cols-1 gap-4 md:grid-cols-2">
          {rowOne}
        </div>
      </div>
      <LaterRowToggle
        laterRow={laterRow}
        onToggle={onToggleLater}
        controlsId={LATER_ROW_ID}
      />
      {laterRow.open ? (
        <div
          id={LATER_ROW_ID}
          className="grid grid-cols-1 gap-4 md:grid-cols-2"
        >
          {rowTwo}
        </div>
      ) : null}
    </div>
  );
}

/** Desktop read-only canvas (no trust spine, e.g. a static preview). */
export function PlainZone({
  zone,
  cards,
  extra,
}: {
  zone: ZoneDef;
  cards: BoardCard[];
  extra?: ReactNode;
}) {
  return (
    <ZoneFrame zone={zone} count={cards.length}>
      {extra}
      {cards.length === 0 ? (
        <Text variant="dim">Nothing here.</Text>
      ) : (
        <div className="flex flex-col gap-2">
          {cards.map((card) => (
            <WhiteboardCard key={card.task_id} card={card} />
          ))}
        </div>
      )}
    </ZoneFrame>
  );
}

export function PlainBoardCanvas({
  zones,
  quotas,
  evidence,
  crossedOnly,
  laterRow,
  onToggleLater,
}: {
  zones: BoardZones;
  quotas: QuotaCard[];
  evidence: BoardEvidence[];
  crossedOnly: boolean;
  laterRow: LaterRow;
  onToggleLater: () => void;
}) {
  return (
    <CanvasGrid
      crossedOnly={crossedOnly}
      laterRow={laterRow}
      onToggleLater={onToggleLater}
      rowOne={ROW_ONE_ZONES.map((zone) => (
        <PlainZone
          key={zone.id}
          zone={zone}
          cards={zones[zone.id]}
          extra={
            zone.id === "today" ? (
              <>
                <QuotaNotes quotas={quotas} />
                <EvidenceNotes evidence={evidence} />
              </>
            ) : undefined
          }
        />
      ))}
      rowTwo={ROW_TWO_ZONES.map((zone) => (
        <PlainZone key={zone.id} zone={zone} cards={zones[zone.id]} />
      ))}
    />
  );
}
