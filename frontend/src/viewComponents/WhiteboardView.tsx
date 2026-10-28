import {
  DndContext,
  DragOverlay,
  PointerSensor,
  pointerWithin,
  useDroppable,
  useSensor,
  useSensors,
  type CollisionDetection,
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
  useCallback,
  useEffect,
  useRef,
  useState,
  type ButtonHTMLAttributes,
  type HTMLAttributes,
  type ReactNode,
} from "react";
import { useWhiteboard } from "../hooks/useWhiteboard";
import { useBoardCoach, type BoardCoachState } from "../hooks/useBoardCoach";
import { useLogQuota, type QuotaLog } from "../hooks/useQuotas";
import {
  useWhiteboardActions,
  type WhiteboardActionHandlers,
} from "../hooks/useWhiteboardActions";
import type {
  BoardCard,
  BoardEvidence,
  BoardNeighbours,
  BoardPlaceZone,
  BoardZone,
  BoardZones,
  WhiteboardRead,
} from "../types/whiteboard";
import type { WhiteboardViewPayload } from "../types/whiteboard";
import type { QuotaCard } from "../types/tasks";
import {
  Button,
  Heading,
  Input,
  LoadingText,
  SectionLabel,
  Text,
  cn,
  useIsMobileLayout,
  useIsWideLayout,
} from "../ui";
import {
  BACKLOG_PAGE_SIZE,
  backlogLoadMoreLabel,
  backlogPage,
  filterBacklog,
} from "../lib/backlogFilter";
import {
  ZONE_DROP_PREFIX,
  pickBoardCollision,
  resolveBoardDrop,
} from "../lib/boardDrop";
import { BacklogDrawer } from "../components/BacklogDrawer";
import { BoardTaskDetailModal } from "../components/BoardTaskDetailModal";
import { CoachMargin } from "../components/CoachMargin";
import { LearningDetailModal } from "../components/LearningDetailModal";
import { usePlannerHandoff } from "../components/PlannerHandoff";
import type { BoardLearningCard, BoardSuggestion } from "../api/coaching";
import type { ViewComponentAction, ViewComponentProps } from "./registry";
import { WhiteboardCard, type WhiteboardCardHandlers } from "./WhiteboardCard";

export type { WhiteboardViewPayload } from "../types/whiteboard";

type ZoneDef = { id: BoardZone; label: string };

/** The folded second row: its open state and how much THIS WEEK + SOMEDAY hold. */
type LaterRow = { open: boolean; count: number };

/**
 * The board reads as two rows. The first row is the day itself: what is left
 * to do beside what already got crossed off. The second row is everything
 * beyond the day — this week and the backlog — and it stays folded away until
 * asked for, so the screen answers "what do I do now?" before "what is left?".
 */
const ROW_ONE_ZONES: ZoneDef[] = [
  { id: "today", label: "Today" },
  { id: "crossed_off", label: "Crossed off" },
];
const ROW_TWO_ZONES: ZoneDef[] = [
  { id: "this_week", label: "This week" },
  { id: "someday", label: "Someday" },
];
const ZONES: ZoneDef[] = [...ROW_ONE_ZONES, ...ROW_TWO_ZONES];

/** The second row's control and its target share this id. */
const LATER_ROW_ID = "whiteboard-later-row";

const EMPTY_ZONES: BoardZones = {
  today: [],
  this_week: [],
  someday: [],
  crossed_off: [],
};

const CROSSED_ONLY_NOTE =
  "Everything else is clear. Here's what you crossed off.";

/** Why the scheduling action can't run: the handoff has nothing to send. */
const NOTHING_TODAY_NOTE = "Nothing on today's board";

/**
 * Press-and-hold before a card drags. Holding anywhere on a note grabs it, so
 * an ordinary click on its buttons or menu stays an ordinary click (#round 5).
 */
const DRAG_DELAY_MS = 200;

/** How far the pointer may drift before the held press stops counting as one. */
const DRAG_TOLERANCE_PX = 8;

/**
 * How much of the first screen the day row may use. The subtraction is the
 * off-canvas chrome above it — nav, board header, the fold row and their gaps —
 * kept a little short so an expanded later row starts inside the first screen.
 * This is the board's one deliberate scroll region: without it a dense Today
 * pushes THIS WEEK & SOMEDAY thousands of pixels down the page.
 */
const DAY_ROW_FIRST_SCREEN = "max-h-[calc(100vh-17rem)]";

/** Expanded, the day row gives the screen to the later row. */
const DAY_ROW_WITH_LATER_ROW = "max-h-96";

/**
 * Only what the pointer is actually over can receive a release. Over the folded
 * second row (or the coach margin) the collision list is empty, so the drop is
 * a no-op instead of snapping to whichever section happens to be nearest.
 */
const boardCollisionDetection: CollisionDetection = (args) =>
  pickBoardCollision(pointerWithin(args));

/** "Thursday, 23 October" in the reader's locale, for the board header. */
function formatBoardDate(iso: string | null | undefined): string | null {
  if (!iso) return null;
  const date = new Date(`${iso}T00:00:00`);
  if (Number.isNaN(date.getTime())) return null;
  const weekday = new Intl.DateTimeFormat("en-GB", {
    weekday: "long",
  }).format(date);
  const month = new Intl.DateTimeFormat("en-GB", { month: "long" }).format(
    date,
  );
  return `${weekday}, ${date.getDate()} ${month}`.toUpperCase();
}

/**
 * Mockup D's board header: serif title, date, honest counts and the one
 * scheduling action. The counts are the truth about the board, never a score.
 */
function BoardHeader({
  date,
  zones,
  onPlanToday,
  compact = false,
}: {
  date?: string | null;
  zones: BoardZones;
  onPlanToday?: () => void;
  compact?: boolean;
}) {
  const open =
    zones.today.length + zones.this_week.length + zones.someday.length;
  const crossed = zones.crossed_off.length;
  const nothingToday = zones.today.length === 0;
  const formatted = formatBoardDate(date);
  return (
    <header
      data-testid="whiteboard-header"
      className={cn(
        "flex flex-wrap items-end justify-between gap-3 px-4",
        compact ? "pb-2 pt-3" : "pb-1 pt-4",
      )}
    >
      <div className="min-w-0">
        {formatted ? <Text variant="micro">{formatted}</Text> : null}
        <Heading as="h2" variant="hero" className="mt-0.5">
          Today’s board
        </Heading>
        <Text variant="label" className="mt-0.5">
          {open} open · {crossed} crossed off
        </Text>
      </div>
      {!compact && onPlanToday ? (
        <Button
          variant="gold-outline"
          size="sm"
          data-testid="whiteboard-plan-today"
          disabled={nothingToday}
          title={nothingToday ? NOTHING_TODAY_NOTE : undefined}
          onClick={onPlanToday}
        >
          Put today on the calendar
        </Button>
      ) : null}
    </header>
  );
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
 * the drag surface only supplies the extra pointer affordance. Opening the
 * detail editor and asking to delete are host concerns, so they arrive as
 * callbacks and stay undefined on a read-only preview.
 */
function handlersFor(
  card: BoardCard,
  zoneCards: BoardCard[],
  boardActions: WhiteboardActionHandlers,
  onOpenCard?: (card: BoardCard) => void,
  onRequestDelete?: (card: BoardCard) => void,
): WhiteboardCardHandlers {
  const index = zoneCards.findIndex((item) => item.task_id === card.task_id);
  const isToday = card.zone === "today";
  const crossedOff = card.zone === "crossed_off";
  return {
    busy: boardActions.busyTaskId === card.task_id,
    canMoveEarlier: isToday && index > 0,
    canMoveLater: isToday && index >= 0 && index < zoneCards.length - 1,
    onOpen: onOpenCard ? () => onOpenCard(card) : undefined,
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
    onDelete: onRequestDelete ? () => onRequestDelete(card) : undefined,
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

const ZONE_STYLE: Record<
  BoardZone,
  { panel: string; tape: string; hint: string }
> = {
  today: {
    panel: "border-accent-gold-soft/50 bg-note-butter/20",
    tape: "bg-accent-gold-pale text-text-secondary",
    hint: "top-left comes first",
  },
  this_week: {
    panel: "border-border-default bg-note-sand/25",
    tape: "bg-accent-gold-pale/80 text-text-secondary",
    hint: "next seven days",
  },
  someday: {
    panel: "border-border-subtle bg-note-cream/60",
    tape: "bg-accent-gold-pale/70 text-text-secondary",
    hint: "not never",
  },
  crossed_off: {
    panel: "border-dashed border-border-default bg-bg-page/60",
    tape: "bg-bg-chip text-text-muted",
    hint: "click one to put it back",
  },
};

function ZoneFrame({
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
              "inline-block shrink-0 -rotate-1 whitespace-nowrap rounded-sm px-2 py-0.5 text-micro font-medium uppercase tracking-label",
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
function LaterRowToggle({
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

function CanvasGrid({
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
function PlainZone({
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

function PlainBoardCanvas({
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

function SortableBoardCard({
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
function useBacklogWindow(cards: BoardCard[], enabled = true) {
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

/** The one-page-at-a-time step the later row's zones and the phone share. */
function LoadMore({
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
function SomedayZoneBody({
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

/**
 * One derived quota note in TODAY. A quota is a cadence, not a task: this is
 * deliberately not a `WhiteboardCard` — no checkbox, no drag, no rank and no zone
 * count — just the week's progress and the one "Log it" gesture. The board read
 * only sends quotas whose week is unmet, so the note leaves the board by itself
 * once the target is reached.
 */
function QuotaNote({
  quota,
  onLog,
  logging,
}: {
  quota: QuotaCard;
  onLog?: (seriesId: string) => void;
  logging?: boolean;
}) {
  return (
    <article
      data-testid="board-quota-card"
      aria-label={`Quota ${quota.title}`}
      className="rounded-md border border-accent-gold-soft/60 bg-note-butter/40 px-3 py-2"
    >
      <div className="flex items-baseline justify-between gap-2">
        <Text variant="body" className="min-w-0 truncate font-medium">
          {quota.title}
        </Text>
        <span aria-label="Quota cadence" className="shrink-0">
          <Text variant="micro">{quota.cadence_label}</Text>
        </span>
      </div>
      <div className="mt-1 flex items-center justify-between gap-2">
        <Text variant="muted" data-testid="board-quota-progress">
          {quota.progress_label}
        </Text>
        {onLog ? (
          <Button
            variant="gold-outline"
            size="sm"
            loading={logging}
            onClick={() => onLog(quota.series_id)}
          >
            Log it
          </Button>
        ) : null}
      </div>
    </article>
  );
}

/**
 * Today's quota notes above the task cards. The list is ordered by the read
 * (oldest anchor first) and carries the shared failure line for a log that did
 * not land, so the gesture has somewhere quiet to say so.
 */
function QuotaNotes({
  quotas,
  quotaLog,
  onLog,
}: {
  quotas: QuotaCard[];
  quotaLog?: QuotaLog;
  onLog?: (seriesId: string) => void;
}) {
  if (quotas.length === 0 && !quotaLog?.error) return null;
  return (
    <div className="flex flex-col gap-2">
      {quotas.map((quota) => (
        <QuotaNote
          key={quota.series_id}
          quota={quota}
          onLog={onLog}
          logging={quotaLog?.loggingSeriesId === quota.series_id}
        />
      ))}
      {quotaLog?.error ? (
        <Text variant="label" role="alert" className="text-accent-red">
          {quotaLog.error}
        </Text>
      ) : null}
    </div>
  );
}

/**
 * The quiet evidence lines for series that lost days: `Meditate · Missed · 2`
 * and `Meditate · owed · 1`. Muted text, no red, no count-as-score: the product
 * witnesses the days, it does not grade them (ADR-0038).
 */
function EvidenceNotes({ evidence }: { evidence: BoardEvidence[] }) {
  if (evidence.length === 0) return null;
  return (
    <div className="flex flex-col gap-1" data-testid="board-evidence">
      {evidence.map((entry) => (
        <Text
          key={entry.series_id}
          variant="label"
          data-testid={`board-evidence-${entry.series_id}`}
        >
          {entry.title}
          {entry.missed > 0 ? ` · Missed · ${entry.missed}` : ""}
          {entry.owed > 0 ? ` · owed · ${entry.owed}` : ""}
        </Text>
      ))}
    </div>
  );
}

function DndZone({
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

function DndBoardCanvas({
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

function BoardCanvas({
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
  boardActions: WhiteboardActionHandlers | null;
  laterRow: LaterRow;
  onToggleLater: () => void;
  onOpenBacklog?: () => void;
  onOpenCard?: (card: BoardCard) => void;
  onRequestDelete?: (card: BoardCard) => void;
}) {
  return boardActions ? (
    <DndBoardCanvas
      zones={zones}
      quotas={quotas}
      evidence={evidence}
      quotaLog={quotaLog}
      onLogQuota={onLogQuota}
      crossedOnly={crossedOnly}
      boardActions={boardActions}
      laterRow={laterRow}
      onToggleLater={onToggleLater}
      onOpenBacklog={onOpenBacklog}
      onOpenCard={onOpenCard}
      onRequestDelete={onRequestDelete}
    />
  ) : (
    <PlainBoardCanvas
      zones={zones}
      quotas={quotas}
      evidence={evidence}
      crossedOnly={crossedOnly}
      laterRow={laterRow}
      onToggleLater={onToggleLater}
    />
  );
}

/**
 * One labelled list on the phone. The later row's THIS WEEK list pages the
 * same way the canvas zone does, so a long week never renders every card on a
 * phone either; the other lists keep showing what they hold.
 */
function MobileSection({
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
function MobileSomeday({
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
function MobileBoardList({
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

function BoardSurface({
  date,
  zones,
  quotas,
  evidence,
  quotaLog,
  onLogQuota,
  isMobile,
  isWide,
  boardActions,
  coach,
  onOpenSuggestionTask,
  onOpenLearning,
  onPlanToday,
  onOpenBacklog,
  onOpenCard,
  onRequestDelete,
}: {
  date?: string | null;
  zones: BoardZones;
  /** The derived, still-unmet quota cards the read embedded. */
  quotas: QuotaCard[];
  /** The derived Missed/owed lines the read embedded (additive). */
  evidence: BoardEvidence[];
  quotaLog?: QuotaLog;
  onLogQuota?: (seriesId: string) => void;
  isMobile: boolean;
  /** Wide desktop: the coach becomes the right-hand margin column. */
  isWide: boolean;
  boardActions: WhiteboardActionHandlers | null;
  coach: BoardCoachState | null;
  /** Open the card a coach suggestion names; absent on a read-only preview. */
  onOpenSuggestionTask?: (suggestion: BoardSuggestion) => void;
  /** Open a learning card's evidence; absent on a read-only preview. */
  onOpenLearning?: (card: BoardLearningCard) => void;
  onPlanToday?: () => void;
  onOpenBacklog?: () => void;
  onOpenCard?: (card: BoardCard) => void;
  onRequestDelete?: (card: BoardCard) => void;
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
      onAcceptSuggestion={(suggestion) =>
        void coach.acceptSuggestion(suggestion)
      }
      onDiscussSuggestion={(suggestion) =>
        void coach.discussSuggestion(suggestion)
      }
      onOpenSuggestionTask={onOpenSuggestionTask}
      onOpenLearning={onOpenLearning}
    />
  ) : null;

  // A board carrying only quota notes is not empty: the notes live in TODAY
  // without being task cards, so they must keep the canvas (and their Log it
  // gesture) on screen.
  const empty =
    quotas.length === 0 &&
    evidence.length === 0 &&
    ZONES.every((zone) => zones[zone.id].length === 0);
  const crossedOnly =
    zones.crossed_off.length > 0 &&
    ZONES.every(
      (zone) => zone.id === "crossed_off" || zones[zone.id].length === 0,
    );

  // Starts folded: the day is the default screen, the rest is one row away.
  const [laterOpen, setLaterOpen] = useState(false);
  const laterCount = zones.this_week.length + zones.someday.length;
  const laterRow: LaterRow = { open: laterOpen, count: laterCount };
  const toggleLater = () => setLaterOpen((open) => !open);

  const boardBody = empty ? (
    <EmptyBoard />
  ) : (
    <BoardCanvas
      zones={zones}
      quotas={quotas}
      evidence={evidence}
      quotaLog={quotaLog}
      onLogQuota={onLogQuota}
      crossedOnly={crossedOnly}
      boardActions={boardActions}
      laterRow={laterRow}
      onToggleLater={toggleLater}
      onOpenBacklog={onOpenBacklog}
      onOpenCard={onOpenCard}
      onRequestDelete={onRequestDelete}
    />
  );

  if (isMobile) {
    return (
      <div
        data-testid="whiteboard-view"
        className="flex min-h-0 flex-1 flex-col"
      >
        <MobileBoardList
          zones={zones}
          quotas={quotas}
          evidence={evidence}
          quotaLog={quotaLog}
          onLogQuota={onLogQuota}
          crossedOnly={crossedOnly}
          boardActions={boardActions}
          laterRow={laterRow}
          onToggleLater={toggleLater}
          coachSlot={coachSlot}
          onPlanToday={onPlanToday}
          onOpenBacklog={onOpenBacklog}
          onOpenCard={onOpenCard}
        />
      </div>
    );
  }

  return (
    <div data-testid="whiteboard-view" className="flex min-h-0 flex-1 flex-col">
      {/* One scroll for the whole middle pane: the header scrolls away with the
          board, and the coach column shares the page instead of holding its own
          scrollbar beside a page that could not move. */}
      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="flex min-h-full flex-col">
          <BoardHeader date={date} zones={zones} onPlanToday={onPlanToday} />
          <div className="flex flex-1">
            <div className="flex min-w-0 flex-1 flex-col px-4 pb-6">
              {!isWide && coachSlot ? (
                <div className="mb-3">{coachSlot}</div>
              ) : null}
              {boardBody}
            </div>
            {isWide ? (
              <aside
                data-testid="whiteboard-coach-column"
                aria-label="Coach"
                className="w-[178px] shrink-0 border-l border-border-subtle px-3 py-3 xl:w-[224px]"
              >
                {coachSlot}
              </aside>
            ) : null}
          </div>
        </div>
      </div>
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
  const quotaLog = useLogQuota();
  const handoff = usePlannerHandoff();
  const isWide = useIsWideLayout();
  const [backlogOpen, setBacklogOpen] = useState(false);
  // The card is a Task summary; the detail editor fetches the full record.
  const [detailTaskId, setDetailTaskId] = useState<string | null>(null);
  // The learning card has no card on the board, so its detail gets its own modal.
  const [learningId, setLearningId] = useState<string | null>(null);
  // The card whose editor reported a write. Cleared on open and on close, so a
  // burst of edits in one visit produces exactly one coach re-read.
  const changedTaskId = useRef<string | null>(null);
  // The learning whose modal reported a write; same one-read-per-visit rule.
  const learningChanged = useRef(false);

  const openDetail = useCallback((taskId: string) => {
    changedTaskId.current = null;
    setDetailTaskId(taskId);
  }, []);

  const openCard = useCallback(
    (card: BoardCard) => openDetail(card.task_id),
    [openDetail],
  );

  // Every way out of the detail runs this: a write that landed asks the coach to
  // re-read the board once the editor closes, so suggestions reflect the new board.
  function closeDetail() {
    const changed = changedTaskId.current;
    changedTaskId.current = null;
    setDetailTaskId(null);
    if (changed) void coach.refresh(changed);
  }

  // The learning card is a coach read too: an edit or archive from its modal
  // changes the record the card names, so the margin re-reads on close.
  function closeLearning() {
    const changed = learningChanged.current;
    learningChanged.current = false;
    setLearningId(null);
    if (changed) void coach.refresh();
  }

  // The explicit prop still wins (a host or test can supply it); otherwise the
  // shell's route context sends TODAY's manual order straight to the Planner.
  const planToday =
    onPlanToday ??
    (handoff && board
      ? () =>
          handoff({
            date: board.date,
            taskIds: coachedActions.zones.today.map((card) => card.task_id),
          })
      : undefined);

  return (
    <>
      <BoardSurface
        date={board?.date}
        zones={coachedActions.zones}
        quotas={board?.quotas ?? []}
        evidence={board?.evidence ?? []}
        quotaLog={quotaLog}
        onLogQuota={(seriesId) => void quotaLog.log(seriesId)}
        isMobile={isMobile}
        isWide={isWide}
        boardActions={coachedActions}
        coach={coach}
        onOpenSuggestionTask={(suggestion) => openDetail(suggestion.task_id)}
        onOpenLearning={(card) => setLearningId(card.learning_id)}
        onPlanToday={planToday}
        onOpenBacklog={() => setBacklogOpen(true)}
        onOpenCard={openCard}
        onRequestDelete={boardActions.remove}
      />
      {backlogOpen ? (
        <BacklogDrawer
          open
          onClose={() => setBacklogOpen(false)}
          board={board}
          componentId={componentId}
          actions={actions}
        />
      ) : null}
      {detailTaskId ? (
        <BoardTaskDetailModal
          taskId={detailTaskId}
          onChanged={() => {
            if (detailTaskId !== null) changedTaskId.current = detailTaskId;
          }}
          onClose={closeDetail}
        />
      ) : null}
      {learningId ? (
        <LearningDetailModal
          learningId={learningId}
          onChanged={() => {
            learningChanged.current = true;
          }}
          onClose={closeLearning}
        />
      ) : null}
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
  const isWide = useIsWideLayout();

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
      date={board?.date}
      zones={board?.zones ?? EMPTY_ZONES}
      quotas={board?.quotas ?? []}
      evidence={board?.evidence ?? []}
      isMobile={isMobile}
      isWide={isWide}
      boardActions={null}
      coach={null}
      onPlanToday={onPlanToday}
    />
  );
}
