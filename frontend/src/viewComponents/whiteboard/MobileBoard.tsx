import { type ReactNode } from "react";
import { type QuotaLog } from "../../hooks/useQuotas";
import { type WhiteboardActionHandlers } from "../../hooks/useWhiteboardActions";
import {
  type BoardCard,
  type BoardEvidence,
  type BoardZones,
} from "../../types/whiteboard";
import { type QuotaCard } from "../../types/tasks";
import { Button, SectionLabel, Text } from "../../ui";
import { WhiteboardCard } from "../WhiteboardCard";
import { BoardHeader } from "./BoardHeader";
import { EvidenceNotes, QuotaNotes } from "./BoardNotes";
import { LoadMore, SomedayZoneBody } from "./SomedayBody";
import { useBacklogWindow } from "./useBacklogWindow";
import { LaterRowToggle } from "./ZoneFrames";
import { handlersFor } from "./boardHandlers";
import {
  CROSSED_ONLY_NOTE,
  type LaterRow,
  NOTHING_TODAY_NOTE,
} from "./constants";

/**
 * One labelled list on the phone. The later row's THIS WEEK list pages the
 * same way the canvas zone does, so a long week never renders every card on a
 * phone either; the other lists keep showing what they hold.
 */
export function MobileSection({
  label,
  cards,
  boardActions,
  extra,
  onOpenCard,
  loadMore,
}: {
  label: string;
  cards: BoardCard[];
  boardActions: WhiteboardActionHandlers | null;
  /** Derived content above the cards (TODAY's quota notes). */
  extra?: ReactNode;
  onOpenCard?: (card: BoardCard) => void;
  /** When set, the list shows one page at a time with this Load-more control. */
  loadMore?: { testId: string };
}) {
  const backlog = useBacklogWindow(cards, Boolean(loadMore));
  const shown = loadMore ? backlog.visible : cards;
  const hasExtra = extra !== null && extra !== undefined;
  return (
    <section aria-label={label} className="flex flex-col gap-2">
      <SectionLabel>{label}</SectionLabel>
      {extra}
      {cards.length === 0 && !hasExtra ? (
        <Text variant="dim">Nothing here.</Text>
      ) : (
        <>
          <div className="flex flex-col gap-2">
            {shown.map((card) => (
              <WhiteboardCard
                key={card.task_id}
                card={card}
                layout="mobile"
                handlers={
                  boardActions
                    ? handlersFor(card, cards, boardActions, onOpenCard)
                    : undefined
                }
              />
            ))}
          </div>
          {loadMore && backlog.remaining > 0 ? (
            <LoadMore
              remaining={backlog.remaining}
              testId={loadMore.testId}
              onClick={backlog.loadMore}
            />
          ) : null}
        </>
      )}
    </section>
  );
}

/**
 * The phone's SOMEDAY section: the shared SOMEDAY body drawn as its own
 * section, so a dense backlog searches and pages exactly like the canvas zone.
 * The row fold above it owns the collapsed state; this is only the contents.
 */
export function MobileSomeday({
  cards,
  boardActions,
  onOpenBacklog,
  onOpenCard,
}: {
  cards: BoardCard[];
  boardActions: WhiteboardActionHandlers | null;
  onOpenBacklog?: () => void;
  onOpenCard?: (card: BoardCard) => void;
}) {
  return (
    <SomedayZoneBody
      layout="mobile"
      cards={cards}
      onOpenBacklog={onOpenBacklog}
      renderCards={(visible) => (
        <div className="flex flex-col gap-2">
          {visible.map((card) => (
            <WhiteboardCard
              key={card.task_id}
              card={card}
              layout="mobile"
              handlers={
                boardActions
                  ? handlersFor(card, cards, boardActions, onOpenCard)
                  : undefined
              }
            />
          ))}
        </div>
      )}
    />
  );
}

/**
 * Mobile: the same two rows, reduced to a list — Today and Crossed off first,
 * then the folded This week + Someday row. Up/down stand in for drag,
 * cross-off/restore are buttons, and a thin dot carries the card's tint. No
 * canvas control appears.
 */
export function MobileBoardList({
  zones,
  quotas,
  evidence,
  quotaLog,
  onLogQuota,
  crossedOnly,
  boardActions,
  laterRow,
  onToggleLater,
  coachSlot,
  onPlanToday,
  onOpenBacklog,
  onOpenCard,
}: {
  zones: BoardZones;
  quotas: QuotaCard[];
  evidence: BoardEvidence[];
  quotaLog?: QuotaLog;
  onLogQuota?: (seriesId: string) => void;
  crossedOnly: boolean;
  boardActions: WhiteboardActionHandlers | null;
  laterRow: LaterRow;
  onToggleLater: () => void;
  coachSlot?: ReactNode;
  onPlanToday?: () => void;
  onOpenBacklog?: () => void;
  onOpenCard?: (card: BoardCard) => void;
}) {
  return (
    <div
      data-testid="whiteboard-mobile-list"
      className="flex min-h-0 flex-1 flex-col overflow-y-auto"
    >
      <div className="flex flex-col">
        <BoardHeader zones={zones} compact />
      </div>
      <div className="flex flex-col gap-5 px-4 pb-4 pt-2">
        {coachSlot}
        {crossedOnly ? <Text variant="dim">{CROSSED_ONLY_NOTE}</Text> : null}
        <MobileSection
          label="Today"
          cards={zones.today}
          boardActions={boardActions}
          extra={
            <>
              <QuotaNotes
                quotas={quotas}
                quotaLog={quotaLog}
                onLog={onLogQuota}
              />
              <EvidenceNotes evidence={evidence} />
            </>
          }
          onOpenCard={onOpenCard}
        />
        <MobileSection
          label="Crossed off"
          cards={zones.crossed_off}
          boardActions={boardActions}
          onOpenCard={onOpenCard}
        />
        <LaterRowToggle
          laterRow={laterRow}
          onToggle={onToggleLater}
          controlsId="whiteboard-later-row"
        />
        {laterRow.open ? (
          <div id="whiteboard-later-row" className="flex flex-col gap-5">
            <MobileSection
              label="This week"
              cards={zones.this_week}
              boardActions={boardActions}
              onOpenCard={onOpenCard}
              loadMore={{ testId: "this-week-load-more" }}
            />
            <MobileSomeday
              cards={zones.someday}
              boardActions={boardActions}
              onOpenBacklog={onOpenBacklog}
              onOpenCard={onOpenCard}
            />
          </div>
        ) : null}
      </div>
      {/*
        Ticket #223 wires the planner handoff here. The callback is the whole
        wiring seam; until it is supplied the sticky action is present but inert.
        An empty TODAY is why the action was a silent no-op, so it is disabled
        until the board actually has something to hand off (F-03).
      */}
      <div className="sticky bottom-0 mt-auto border-t border-border-subtle bg-bg-rail px-4 py-3">
        <Button
          variant="gold-outline"
          size="sm"
          fullWidth
          data-testid="whiteboard-plan-today"
          disabled={!onPlanToday || zones.today.length === 0}
          title={zones.today.length === 0 ? NOTHING_TODAY_NOTE : undefined}
          onClick={() => onPlanToday?.()}
        >
          Put today on the calendar
        </Button>
      </div>
    </div>
  );
}
