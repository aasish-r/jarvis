import {
  DndContext,
  PointerSensor,
  closestCorners,
  useDroppable,
  useSensor,
  useSensors,
  type DragEndEvent,
} from "@dnd-kit/core";
import {
  SortableContext,
  useSortable,
  verticalListSortingStrategy,
} from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import {
  useEffect,
  useState,
  type ButtonHTMLAttributes,
  type ReactNode,
} from "react";
import { useWhiteboard } from "../hooks/useWhiteboard";
import { useBoardCoach, type BoardCoachState } from "../hooks/useBoardCoach";
import {
  useWhiteboardActions,
  type BoardNeighbours,
  type WhiteboardActionHandlers,
} from "../hooks/useWhiteboardActions";
import type {
  BoardCard,
  BoardPlaceZone,
  BoardZone,
  BoardZones,
  WhiteboardRead,
} from "../types/whiteboard";
import type { WhiteboardViewPayload } from "../types/whiteboard";
import { Button, LoadingText, SectionLabel, Text, cn } from "../ui";
import { BacklogDrawer } from "../components/BacklogDrawer";
import { CoachMargin } from "../components/CoachMargin";
import { useHandoffLauncher } from "../components/HandoffSheet";
import type { ViewComponentAction, ViewComponentProps } from "./registry";
import { WhiteboardCard, type WhiteboardCardHandlers } from "./WhiteboardCard";

export type { WhiteboardViewPayload } from "../types/whiteboard";

/**
 * The board is desktop canvas on `/` and a Today list on the phone — never a
 * tiny canvas (#218). The breakpoint matches the rest of the app (`md` = 768px).
 */
const MOBILE_QUERY = "(max-width: 767px)";

const ZONES: { id: BoardZone; label: string }[] = [
  { id: "today", label: "Today" },
  { id: "this_week", label: "This week" },
  { id: "someday", label: "Someday" },
  { id: "crossed_off", label: "Crossed off" },
];

const EMPTY_ZONES: BoardZones = {
  today: [],
  this_week: [],
  someday: [],
  crossed_off: [],
};

const CROSSED_ONLY_NOTE =
  "Everything else is clear. Here's what you crossed off.";

/** Droppable zone ids are namespaced so a drop can never be mistaken for a card. */
const ZONE_DROP_PREFIX = "board-zone-";

function useIsMobileLayout(): boolean {
  const [isMobile, setIsMobile] = useState(() =>
    typeof window !== "undefined" && typeof window.matchMedia === "function"
      ? window.matchMedia(MOBILE_QUERY).matches
      : false,
  );

  useEffect(() => {
    if (
      typeof window === "undefined" ||
      typeof window.matchMedia !== "function"
    ) {
      return;
    }
    const query = window.matchMedia(MOBILE_QUERY);
    const handleChange = () => setIsMobile(query.matches);
    handleChange();
    query.addEventListener?.("change", handleChange);
    return () => query.removeEventListener?.("change", handleChange);
  }, []);

  return isMobile;
}

/** Move one place up within a manual zone; neighbours describe the new slot. */
function earlierNeighbours(
  cards: BoardCard[],
  taskId: string,
): BoardNeighbours {
  const index = cards.findIndex((card) => card.task_id === taskId);
  const remaining = cards.filter((card) => card.task_id !== taskId);
  const target = index - 1;
  return {
    beforeTaskId: remaining[target]?.task_id,
    afterTaskId: remaining[target - 1]?.task_id,
  };
}

/** Move one place down within a manual zone; neighbours describe the new slot. */
function laterNeighbours(cards: BoardCard[], taskId: string): BoardNeighbours {
  const index = cards.findIndex((card) => card.task_id === taskId);
  const remaining = cards.filter((card) => card.task_id !== taskId);
  const target = index + 1;
  return {
    beforeTaskId: remaining[target]?.task_id,
    afterTaskId: remaining[target - 1]?.task_id,
  };
}

/**
 * The controls for one card. Every gesture has a button/menu equivalent here;
 * the drag surface only supplies the extra pointer affordance.
 */
function handlersFor(
  card: BoardCard,
  zoneCards: BoardCard[],
  boardActions: WhiteboardActionHandlers,
): WhiteboardCardHandlers {
  const index = zoneCards.findIndex((item) => item.task_id === card.task_id);
  const isToday = card.zone === "today";
  const crossedOff = card.zone === "crossed_off";
  return {
    busy: boardActions.busyTaskId === card.task_id,
    canMoveEarlier: isToday && index > 0,
    canMoveLater: isToday && index >= 0 && index < zoneCards.length - 1,
    onComplete: crossedOff ? undefined : () => boardActions.complete(card),
    onRestore: crossedOff ? () => boardActions.restore(card) : undefined,
    onMoveEarlier: isToday
      ? () =>
          boardActions.place(
            card,
            "today",
            earlierNeighbours(zoneCards, card.task_id),
          )
      : undefined,
    onMoveLater: isToday
      ? () =>
          boardActions.place(
            card,
            "today",
            laterNeighbours(zoneCards, card.task_id),
          )
      : undefined,
    onMoveTo: crossedOff
      ? undefined
      : (zone: BoardPlaceZone) => boardActions.place(card, zone),
    onColor: crossedOff
      ? undefined
      : (color) => boardActions.color(card, color),
  };
}

/**
 * Fire the coach's once-per-session gesture triggers alongside a board write.
 * The hook itself guards duplicates; this only names the two gestures the
 * board can qualify today (a stale card pulled to TODAY, and the overcommitted
 * shape). "Card added" is reserved for the capture surface that lands later.
 */
function withCoachTriggers(
  boardActions: WhiteboardActionHandlers,
  coach: BoardCoachState,
): WhiteboardActionHandlers {
  return {
    ...boardActions,
    place(card, zone, neighbours) {
      boardActions.place(card, zone, neighbours);
      if (zone !== "today") return;
      const todayAfter = [
        ...boardActions.zones.today.filter(
          (item) => item.task_id !== card.task_id,
        ),
        { ...card, zone },
      ];
      coach.notifyPulledToToday(card, todayAfter);
      coach.notifyOvercommitted(todayAfter);
    },
    complete(card) {
      boardActions.complete(card);
      coach.notifyCrossedOff();
    },
  };
}

function GhostCard() {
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
function EmptyBoard() {
  return (
    <div className="flex min-h-0 flex-1 flex-col justify-center gap-3 p-6">
      <Text variant="prose">
        Nothing on the board yet. One sentence is enough to start.
      </Text>
      <GhostCard />
    </div>
  );
}

function ZoneFrame({
  zone,
  count,
  dropRef,
  isOver,
  action,
  children,
}: {
  zone: { id: BoardZone; label: string };
  count: number;
  dropRef?: (node: HTMLElement | null) => void;
  isOver?: boolean;
  action?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section
      ref={dropRef}
      aria-label={zone.label}
      data-zone={zone.id}
      className={cn(
        "flex min-h-0 flex-col gap-2 rounded-lg transition-colors",
        isOver && "bg-accent-gold-pale/30",
      )}
    >
      <div className="flex items-baseline justify-between gap-2">
        <SectionLabel>{zone.label}</SectionLabel>
        <div className="flex items-baseline gap-2">
          {zone.id === "crossed_off" && count > 0 ? (
            <Text variant="micro">{count} crossed off</Text>
          ) : null}
          {action}
        </div>
      </div>
      {children}
    </section>
  );
}

function CanvasGrid({
  crossedOnly,
  coachSlot,
  handoffSlot,
  children,
}: {
  crossedOnly: boolean;
  coachSlot?: ReactNode;
  handoffSlot?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div
      data-testid="whiteboard-canvas"
      className="grid min-h-0 flex-1 auto-rows-min grid-cols-1 gap-4 overflow-y-auto p-4 md:grid-cols-2"
    >
      {coachSlot ? <div className="md:col-span-2">{coachSlot}</div> : null}
      {handoffSlot ? (
        <div className="flex justify-end md:col-span-2">{handoffSlot}</div>
      ) : null}
      {crossedOnly ? (
        <Text variant="dim" className="md:col-span-2">
          {CROSSED_ONLY_NOTE}
        </Text>
      ) : null}
      {children}
    </div>
  );
}

/** Desktop read-only canvas (no trust spine, e.g. a static preview). */
function PlainZone({
  zone,
  cards,
}: {
  zone: { id: BoardZone; label: string };
  cards: BoardCard[];
}) {
  return (
    <ZoneFrame zone={zone} count={cards.length}>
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

function PlainBoardCanvas({
  zones,
  crossedOnly,
  coachSlot,
}: {
  zones: BoardZones;
  crossedOnly: boolean;
  coachSlot?: ReactNode;
}) {
  return (
    <CanvasGrid crossedOnly={crossedOnly} coachSlot={coachSlot}>
      {ZONES.map((zone) => (
        <PlainZone key={zone.id} zone={zone} cards={zones[zone.id]} />
      ))}
    </CanvasGrid>
  );
}

function SortableBoardCard({
  card,
  zoneCards,
  boardActions,
}: {
  card: BoardCard;
  zoneCards: BoardCard[];
  boardActions: WhiteboardActionHandlers;
}) {
  const {
    attributes,
    listeners,
    setNodeRef,
    transform,
    transition,
    isDragging,
  } = useSortable({ id: card.task_id, data: { zone: card.zone } });
  const style = transform
    ? { transform: CSS.Translate.toString(transform), transition }
    : { transition };
  const dragHandleProps = {
    ...(listeners as unknown as ButtonHTMLAttributes<HTMLButtonElement>),
    ...attributes,
  };

  return (
    <div
      ref={setNodeRef}
      style={style}
      className={cn(isDragging && "opacity-50")}
    >
      <WhiteboardCard
        card={card}
        handlers={handlersFor(card, zoneCards, boardActions)}
        dragHandleProps={dragHandleProps}
      />
    </div>
  );
}

function DndZone({
  zone,
  cards,
  boardActions,
  onOpenBacklog,
}: {
  zone: { id: BoardZone; label: string };
  cards: BoardCard[];
  boardActions: WhiteboardActionHandlers;
  onOpenBacklog?: () => void;
}) {
  const crossedOff = zone.id === "crossed_off";
  // CROSSED OFF is not a drop target (#218); completion owns that crossing.
  const { setNodeRef, isOver } = useDroppable({
    id: `${ZONE_DROP_PREFIX}${zone.id}`,
    data: { zone: zone.id },
    disabled: crossedOff,
  });

  return (
    <ZoneFrame
      zone={zone}
      count={cards.length}
      dropRef={setNodeRef}
      isOver={isOver && !crossedOff}
      action={
        zone.id === "someday" && onOpenBacklog ? (
          <Button variant="text" size="sm" onClick={onOpenBacklog}>
            Backlog drawer
          </Button>
        ) : undefined
      }
    >
      {cards.length === 0 ? (
        <Text variant="dim">Nothing here.</Text>
      ) : crossedOff ? (
        <div className="flex flex-col gap-2">
          {cards.map((card) => (
            <WhiteboardCard
              key={card.task_id}
              card={card}
              handlers={handlersFor(card, cards, boardActions)}
            />
          ))}
        </div>
      ) : (
        <SortableContext
          items={cards.map((card) => card.task_id)}
          strategy={verticalListSortingStrategy}
        >
          <div className="flex flex-col gap-2">
            {cards.map((card) => (
              <SortableBoardCard
                key={card.task_id}
                card={card}
                zoneCards={cards}
                boardActions={boardActions}
              />
            ))}
          </div>
        </SortableContext>
      )}
    </ZoneFrame>
  );
}

function DndBoardCanvas({
  zones,
  crossedOnly,
  boardActions,
  coachSlot,
  handoffSlot,
  onOpenBacklog,
}: {
  zones: BoardZones;
  crossedOnly: boolean;
  boardActions: WhiteboardActionHandlers;
  coachSlot?: ReactNode;
  handoffSlot?: ReactNode;
  onOpenBacklog?: () => void;
}) {
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
  );

  const cardById = new Map<string, BoardCard>();
  for (const cards of Object.values(zones)) {
    for (const card of cards) cardById.set(card.task_id, card);
  }

  function handleDragEnd(event: DragEndEvent) {
    const { active, over } = event;
    if (!over) return;
    const taskId = String(active.id);
    const card = cardById.get(taskId);
    if (!card || card.zone === "crossed_off") return;

    const overId = String(over.id);
    let targetZone: BoardPlaceZone;
    let overTaskId: string | null = null;
    if (overId.startsWith(ZONE_DROP_PREFIX)) {
      const zone = overId.slice(ZONE_DROP_PREFIX.length) as BoardZone;
      if (zone === "crossed_off") return;
      targetZone = zone;
    } else {
      const overCard = cardById.get(overId);
      if (!overCard || overCard.zone === "crossed_off") return;
      if (overCard.task_id === taskId) return;
      targetZone = overCard.zone;
      overTaskId = overCard.task_id;
    }

    // Only TODAY is manually ordered; the other zones keep their read order.
    if (targetZone === card.zone && card.zone !== "today") return;

    const remaining = zones[targetZone].filter(
      (item) => item.task_id !== taskId,
    );
    let index = remaining.length;
    if (overTaskId) {
      const overIndex = remaining.findIndex(
        (item) => item.task_id === overTaskId,
      );
      if (overIndex !== -1) index = overIndex;
    }
    const neighbours: BoardNeighbours | undefined =
      targetZone === "someday"
        ? undefined
        : {
            beforeTaskId: remaining[index]?.task_id,
            afterTaskId: remaining[index - 1]?.task_id,
          };
    boardActions.place(card, targetZone, neighbours);
  }

  return (
    <DndContext
      sensors={sensors}
      collisionDetection={closestCorners}
      onDragEnd={handleDragEnd}
    >
      <CanvasGrid
        crossedOnly={crossedOnly}
        coachSlot={coachSlot}
        handoffSlot={handoffSlot}
      >
        {ZONES.map((zone) => (
          <DndZone
            key={zone.id}
            zone={zone}
            cards={zones[zone.id]}
            boardActions={boardActions}
            onOpenBacklog={onOpenBacklog}
          />
        ))}
      </CanvasGrid>
    </DndContext>
  );
}

function BoardCanvas({
  zones,
  crossedOnly,
  boardActions,
  coachSlot,
  handoffSlot,
  onOpenBacklog,
}: {
  zones: BoardZones;
  crossedOnly: boolean;
  boardActions: WhiteboardActionHandlers | null;
  coachSlot?: ReactNode;
  handoffSlot?: ReactNode;
  onOpenBacklog?: () => void;
}) {
  return boardActions ? (
    <DndBoardCanvas
      zones={zones}
      crossedOnly={crossedOnly}
      boardActions={boardActions}
      coachSlot={coachSlot}
      handoffSlot={handoffSlot}
      onOpenBacklog={onOpenBacklog}
    />
  ) : (
    <PlainBoardCanvas
      zones={zones}
      crossedOnly={crossedOnly}
      coachSlot={coachSlot}
    />
  );
}

function MobileSection({
  label,
  cards,
  boardActions,
}: {
  label: string;
  cards: BoardCard[];
  boardActions: WhiteboardActionHandlers | null;
}) {
  return (
    <section aria-label={label} className="flex flex-col gap-2">
      <SectionLabel>{label}</SectionLabel>
      {cards.length === 0 ? (
        <Text variant="dim">Nothing here.</Text>
      ) : (
        <div className="flex flex-col gap-2">
          {cards.map((card) => (
            <WhiteboardCard
              key={card.task_id}
              card={card}
              layout="mobile"
              handlers={
                boardActions
                  ? handlersFor(card, cards, boardActions)
                  : undefined
              }
            />
          ))}
        </div>
      )}
    </section>
  );
}

/**
 * Mobile: a deliberate reduction of the board — Today, This week, a collapsed
 * backlog and Crossed off. Up/down stand in for drag, cross-off/restore are
 * buttons, and a thin dot carries the card's tint. No canvas control appears.
 */
function MobileBoardList({
  zones,
  crossedOnly,
  boardActions,
  coachSlot,
  onPlanToday,
}: {
  zones: BoardZones;
  crossedOnly: boolean;
  boardActions: WhiteboardActionHandlers | null;
  coachSlot?: ReactNode;
  onPlanToday?: () => void;
}) {
  const [backlogOpen, setBacklogOpen] = useState(false);

  return (
    <div
      data-testid="whiteboard-mobile-list"
      className="flex min-h-0 flex-1 flex-col overflow-y-auto"
    >
      <div className="flex flex-col gap-5 p-4">
        {coachSlot}
        {crossedOnly ? <Text variant="dim">{CROSSED_ONLY_NOTE}</Text> : null}
        <MobileSection
          label="Today"
          cards={zones.today}
          boardActions={boardActions}
        />
        <MobileSection
          label="This week"
          cards={zones.this_week}
          boardActions={boardActions}
        />
        <section aria-label="Backlog" className="flex flex-col gap-2">
          <Button
            variant="ghost"
            size="sm"
            fullWidth
            aria-expanded={backlogOpen}
            aria-controls="whiteboard-backlog"
            onClick={() => setBacklogOpen((open) => !open)}
          >
            Backlog · {zones.someday.length} parked
          </Button>
          {backlogOpen ? (
            <div id="whiteboard-backlog">
              <MobileSection
                label="Backlog cards"
                cards={zones.someday}
                boardActions={boardActions}
              />
            </div>
          ) : null}
        </section>
        <MobileSection
          label="Crossed off"
          cards={zones.crossed_off}
          boardActions={boardActions}
        />
      </div>
      {/*
        Ticket #223 wires the planner handoff here. The callback is the whole
        wiring seam; until it is supplied the sticky action is present but inert.
      */}
      <div className="sticky bottom-0 mt-auto border-t border-border-subtle bg-bg-rail px-4 py-3">
        <Button
          variant="gold-outline"
          size="sm"
          fullWidth
          data-testid="whiteboard-plan-today"
          disabled={!onPlanToday}
          onClick={() => onPlanToday?.()}
        >
          Put today on the calendar
        </Button>
      </div>
    </div>
  );
}

function BoardSurface({
  zones,
  isMobile,
  boardActions,
  coach,
  onPlanToday,
  onOpenBacklog,
}: {
  zones: BoardZones;
  isMobile: boolean;
  boardActions: WhiteboardActionHandlers | null;
  coach: BoardCoachState | null;
  onPlanToday?: () => void;
  onOpenBacklog?: () => void;
}) {
  const coachSlot: ReactNode = coach ? (
    <CoachMargin
      layout={isMobile ? "mobile" : "desktop"}
      observation={coach.observation}
      ambientLine={coach.ambientLine}
      suggestions={coach.suggestions}
      learningCard={coach.learningCard}
      more={coach.more}
      busySuggestionId={coach.acceptingSuggestionId}
      onDismiss={() => void coach.dismiss()}
      onClearAmbient={coach.dismissAmbient}
      onReplyInChat={(line) => void coach.replyInChat(line)}
      onAcceptSuggestion={(suggestion) =>
        void coach.acceptSuggestion(suggestion)
      }
    />
  ) : null;

  const handoffSlot =
    !isMobile && onPlanToday ? (
      <Button variant="gold-outline" size="sm" onClick={onPlanToday}>
        Put today on the calendar
      </Button>
    ) : null;

  const empty = ZONES.every((zone) => zones[zone.id].length === 0);
  if (empty) {
    return (
      <div
        data-testid="whiteboard-view"
        className="flex min-h-0 flex-1 flex-col overflow-y-auto p-4"
      >
        {coachSlot}
        <EmptyBoard />
      </div>
    );
  }

  const crossedOnly =
    zones.crossed_off.length > 0 &&
    ZONES.every(
      (zone) => zone.id === "crossed_off" || zones[zone.id].length === 0,
    );

  return (
    <div data-testid="whiteboard-view" className="flex min-h-0 flex-1 flex-col">
      {isMobile ? (
        <MobileBoardList
          zones={zones}
          crossedOnly={crossedOnly}
          boardActions={boardActions}
          coachSlot={coachSlot}
          onPlanToday={onPlanToday}
        />
      ) : (
        <BoardCanvas
          zones={zones}
          crossedOnly={crossedOnly}
          boardActions={boardActions}
          coachSlot={coachSlot}
          handoffSlot={handoffSlot}
          onOpenBacklog={onOpenBacklog}
        />
      )}
    </div>
  );
}

function InteractiveBoard({
  board,
  componentId,
  actions,
  isMobile,
  onPlanToday,
}: {
  board: WhiteboardRead | null;
  componentId: string;
  actions: Record<string, ViewComponentAction>;
  isMobile: boolean;
  onPlanToday?: () => void;
}) {
  const boardActions = useWhiteboardActions(board, componentId, actions);
  const coach = useBoardCoach({ board, componentId, actions });
  const coachedActions = withCoachTriggers(boardActions, coach);
  const handoff = useHandoffLauncher();
  const [backlogOpen, setBacklogOpen] = useState(false);

  // The explicit prop still wins (a host or test can supply it); otherwise the
  // shell's route context opens the handoff with TODAY's manual order.
  const planToday =
    onPlanToday ??
    (handoff && board
      ? () =>
          handoff.openHandoff({
            date: board.date,
            taskIds: coachedActions.zones.today.map((card) => card.task_id),
          })
      : undefined);

  return (
    <>
      <BoardSurface
        zones={coachedActions.zones}
        isMobile={isMobile}
        boardActions={coachedActions}
        coach={coach}
        onPlanToday={planToday}
        onOpenBacklog={() => setBacklogOpen(true)}
      />
      <BacklogDrawer
        open={backlogOpen}
        onClose={() => setBacklogOpen(false)}
        board={board}
        componentId={componentId}
        actions={actions}
      />
    </>
  );
}

export interface WhiteboardViewProps extends ViewComponentProps<WhiteboardViewPayload> {
  /**
   * Ticket #223's planner handoff seam. The mobile "Put today on the calendar"
   * action is wired when this callback is supplied; until then it is inert.
   */
  onPlanToday?: () => void;
}

/**
 * `tasks.whiteboard`: the warm paper board from the one board read. It
 * self-fetches (`useWhiteboard`) because the idle home has no Assistant payload.
 * When the host supplies the action allowlist every gesture goes through the
 * Conversation trust spine; without it the board renders read-only.
 */
export function WhiteboardView({
  payload,
  componentId,
  actions,
  onPlanToday,
}: WhiteboardViewProps) {
  const { board, loading } = useWhiteboard(payload.date);
  const isMobile = useIsMobileLayout();

  if (loading) {
    return (
      <div
        data-testid="whiteboard-view"
        className="flex min-h-0 flex-1 flex-col p-4"
      >
        <LoadingText />
      </div>
    );
  }

  if (componentId && actions) {
    return (
      <InteractiveBoard
        board={board}
        componentId={componentId}
        actions={actions}
        isMobile={isMobile}
        onPlanToday={onPlanToday}
      />
    );
  }

  return (
    <BoardSurface
      zones={board?.zones ?? EMPTY_ZONES}
      isMobile={isMobile}
      boardActions={null}
      coach={null}
      onPlanToday={onPlanToday}
    />
  );
}
