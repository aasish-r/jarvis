import {
  DndContext,
  DragOverlay,
  PointerSensor,
  useDroppable,
  useSensor,
  useSensors,
  type DragEndEvent,
  type DragStartEvent,
} from "@dnd-kit/core";
import {
  SortableContext,
  useSortable,
  verticalListSortingStrategy,
} from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import {
  useState,
  type ButtonHTMLAttributes,
  type HTMLAttributes,
  type ReactNode,
} from "react";
import { type QuotaLog } from "../../hooks/useQuotas";
import { type WhiteboardActionHandlers } from "../../hooks/useWhiteboardActions";
import {
  type BoardCard,
  type BoardEvidence,
  type BoardZones,
} from "../../types/whiteboard";
import { type QuotaCard } from "../../types/tasks";
import { Text, cn } from "../../ui";
import { ZONE_DROP_PREFIX, resolveBoardDrop } from "../../lib/boardDrop";
import { WhiteboardCard } from "../WhiteboardCard";
import { EvidenceNotes, QuotaNotes } from "./BoardNotes";
import { LoadMore, SomedayZoneBody } from "./SomedayBody";
import { useBacklogWindow } from "./useBacklogWindow";
import { CanvasGrid, ZoneFrame } from "./ZoneFrames";
import { handlersFor } from "./boardHandlers";
import {
  DRAG_DELAY_MS,
  DRAG_TOLERANCE_PX,
  type LaterRow,
  ROW_ONE_ZONES,
  ROW_TWO_ZONES,
  type ZoneDef,
  boardCollisionDetection,
} from "./constants";

export function SortableBoardCard({
  card,
  zoneCards,
  boardActions,
  onOpenCard,
  onRequestDelete,
}: {
  card: BoardCard;
  zoneCards: BoardCard[];
  boardActions: WhiteboardActionHandlers;
  onOpenCard?: (card: BoardCard) => void;
  onRequestDelete?: (card: BoardCard) => void;
}) {
  const {
    attributes,
    listeners,
    setNodeRef,
    transform,
    transition,
    isDragging,
  } = useSortable({ id: card.task_id, data: { zone: card.zone } });
  // The floating DragOverlay carries the note while it moves, so the source
  // slot only holds a faint ghost instead of transforming (and clipping) here.
  const style =
    !isDragging && transform
      ? { transform: CSS.Translate.toString(transform), transition }
      : { transition };
  // Pointer listeners sit on the whole note (grab anywhere); the handle keeps
  // the keyboard/aria attributes so the note stays one accessible target.
  const dragSurfaceProps = listeners as unknown as HTMLAttributes<HTMLElement>;
  const dragHandleProps =
    attributes as unknown as ButtonHTMLAttributes<HTMLButtonElement>;

  return (
    <div
      ref={setNodeRef}
      style={style}
      className={cn(isDragging && "opacity-40")}
    >
      <WhiteboardCard
        card={card}
        // dnd-kit stops the post-drag click once a drag activates, so a plain
        // click here always means "open the detail".
        handlers={handlersFor(
          card,
          zoneCards,
          boardActions,
          onOpenCard,
          onRequestDelete,
        )}
        dragSurfaceProps={dragSurfaceProps}
        dragHandleProps={dragHandleProps}
      />
    </div>
  );
}

export function DndZone({
  zone,
  cards,
  boardActions,
  todaySlot,
  onOpenBacklog,
  onOpenCard,
  onRequestDelete,
}: {
  zone: ZoneDef;
  cards: BoardCard[];
  boardActions: WhiteboardActionHandlers;
  /** TODAY's derived notes (quota cards, Missed evidence) above its task cards. */
  todaySlot?: ReactNode;
  onOpenBacklog?: () => void;
  onOpenCard?: (card: BoardCard) => void;
  onRequestDelete?: (card: BoardCard) => void;
}) {
  const crossedOff = zone.id === "crossed_off";
  // THIS WEEK pages in place; SOMEDAY's own search and window live in
  // SomedayZoneBody so the canvas and the phone share them.
  const paged = zone.id === "this_week";
  const backlog = useBacklogWindow(cards, paged);
  const zoneCards = paged ? backlog.visible : cards;
  // Every zone is a drop target: the three place zones take a placement and
  // CROSSED OFF takes a completion (a drop there crosses the note off).
  const { setNodeRef, isOver } = useDroppable({
    id: `${ZONE_DROP_PREFIX}${zone.id}`,
    data: { zone: zone.id },
  });

  return (
    <ZoneFrame
      zone={zone}
      count={cards.length}
      dropRef={setNodeRef}
      isOver={isOver}
      hint={crossedOff && isOver ? "drop to cross it off" : undefined}
    >
      {todaySlot}
      {zone.id === "someday" ? (
        <SomedayZoneBody
          layout="canvas"
          cards={cards}
          onOpenBacklog={onOpenBacklog}
          renderCards={(visible) => (
            <SortableContext
              items={visible.map((card) => card.task_id)}
              strategy={verticalListSortingStrategy}
            >
              <div className="flex flex-col gap-2">
                {visible.map((card) => (
                  <SortableBoardCard
                    key={card.task_id}
                    card={card}
                    zoneCards={cards}
                    boardActions={boardActions}
                    onOpenCard={onOpenCard}
                    onRequestDelete={onRequestDelete}
                  />
                ))}
              </div>
            </SortableContext>
          )}
        />
      ) : cards.length === 0 ? (
        <Text variant="dim">Nothing here.</Text>
      ) : crossedOff ? (
        <div className="flex flex-col gap-2">
          {cards.map((card) => (
            <WhiteboardCard
              key={card.task_id}
              card={card}
              handlers={handlersFor(
                card,
                cards,
                boardActions,
                onOpenCard,
                onRequestDelete,
              )}
            />
          ))}
        </div>
      ) : (
        <>
          <SortableContext
            items={zoneCards.map((card) => card.task_id)}
            strategy={verticalListSortingStrategy}
          >
            <div className="flex flex-col gap-2">
              {zoneCards.map((card) => (
                <SortableBoardCard
                  key={card.task_id}
                  card={card}
                  zoneCards={cards}
                  boardActions={boardActions}
                  onOpenCard={onOpenCard}
                  onRequestDelete={onRequestDelete}
                />
              ))}
            </div>
          </SortableContext>
          {paged && backlog.remaining > 0 ? (
            <LoadMore
              remaining={backlog.remaining}
              testId="this-week-load-more"
              onClick={backlog.loadMore}
            />
          ) : null}
        </>
      )}
    </ZoneFrame>
  );
}

export function DndBoardCanvas({
  zones,
  quotas,
  evidence,
  quotaLog,
  onLogQuota,
  crossedOnly,
  boardActions,
  laterRow,
  onToggleLater,
  onOpenBacklog,
  onOpenCard,
  onRequestDelete,
}: {
  zones: BoardZones;
  quotas: QuotaCard[];
  evidence: BoardEvidence[];
  quotaLog?: QuotaLog;
  onLogQuota?: (seriesId: string) => void;
  crossedOnly: boolean;
  boardActions: WhiteboardActionHandlers;
  laterRow: LaterRow;
  onToggleLater: () => void;
  onOpenBacklog?: () => void;
  onOpenCard?: (card: BoardCard) => void;
  onRequestDelete?: (card: BoardCard) => void;
}) {
  const [activeCard, setActiveCard] = useState<BoardCard | null>(null);
  const sensors = useSensors(
    useSensor(PointerSensor, {
      activationConstraint: {
        delay: DRAG_DELAY_MS,
        tolerance: DRAG_TOLERANCE_PX,
      },
    }),
  );

  const cardById = new Map<string, BoardCard>();
  for (const cards of Object.values(zones)) {
    for (const card of cards) cardById.set(card.task_id, card);
  }

  function handleDragStart(event: DragStartEvent) {
    setActiveCard(cardById.get(String(event.active.id)) ?? null);
  }

  function handleDragEnd(event: DragEndEvent) {
    setActiveCard(null);
    const card = cardById.get(String(event.active.id));
    if (!card) return;
    const drop = resolveBoardDrop({
      zones,
      card,
      overId: event.over ? String(event.over.id) : null,
    });
    if (!drop) return;
    if (drop.kind === "complete") {
      boardActions.complete(card);
      return;
    }
    boardActions.place(card, drop.zone, drop.neighbours);
  }

  const renderZone = (zone: ZoneDef) => (
    <DndZone
      key={zone.id}
      zone={zone}
      cards={zones[zone.id]}
      boardActions={boardActions}
      todaySlot={
        zone.id === "today" ? (
          <>
            <QuotaNotes
              quotas={quotas}
              quotaLog={quotaLog}
              onLog={onLogQuota}
            />
            <EvidenceNotes evidence={evidence} />
          </>
        ) : undefined
      }
      onOpenBacklog={onOpenBacklog}
      onOpenCard={onOpenCard}
      onRequestDelete={onRequestDelete}
    />
  );

  return (
    <DndContext
      sensors={sensors}
      collisionDetection={boardCollisionDetection}
      onDragStart={handleDragStart}
      onDragEnd={handleDragEnd}
      onDragCancel={() => setActiveCard(null)}
    >
      <CanvasGrid
        crossedOnly={crossedOnly}
        laterRow={laterRow}
        onToggleLater={onToggleLater}
        rowOne={ROW_ONE_ZONES.map(renderZone)}
        rowTwo={ROW_TWO_ZONES.map(renderZone)}
      />
      {/*
        The lifted note floats in a portal: a card must be able to cross out of
        its own section (and the zone's scroll box) without being clipped.
      */}
      <DragOverlay className="pointer-events-none">
        {activeCard ? (
          <div className="w-[288px]">
            <WhiteboardCard
              card={activeCard}
              dragging
              handlers={handlersFor(
                activeCard,
                zones[activeCard.zone],
                boardActions,
              )}
            />
          </div>
        ) : null}
      </DragOverlay>
    </DndContext>
  );
}
