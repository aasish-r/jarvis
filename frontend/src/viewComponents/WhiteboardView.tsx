import { useEffect, useState } from "react";
import { useWhiteboard } from "../hooks/useWhiteboard";
import type { BoardCard, BoardZone } from "../types/whiteboard";
import type { WhiteboardViewPayload } from "../types/whiteboard";
import { Button, LoadingText, SectionLabel, Text } from "../ui";
import type { ViewComponentProps } from "./registry";
import { WhiteboardCard } from "./WhiteboardCard";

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

const EMPTY_ZONES: Record<BoardZone, BoardCard[]> = {
  today: [],
  this_week: [],
  someday: [],
  crossed_off: [],
};

const EMPTY_COUNTS: Record<BoardZone, number> = {
  today: 0,
  this_week: 0,
  someday: 0,
  crossed_off: 0,
};

const CROSSED_ONLY_NOTE =
  "Everything else is clear. Here's what you crossed off.";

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

function ZoneCards({ cards }: { cards: BoardCard[] }) {
  if (cards.length === 0) {
    return <Text variant="dim">Nothing here.</Text>;
  }
  return (
    <div className="flex flex-col gap-2">
      {cards.map((card) => (
        <WhiteboardCard key={card.task_id} card={card} />
      ))}
    </div>
  );
}

/** Desktop: four labelled zones laid out with grid, no pixel positions. */
function BoardCanvas({
  zones,
  crossedOnly,
}: {
  zones: Record<BoardZone, BoardCard[]>;
  crossedOnly: boolean;
}) {
  return (
    <div
      data-testid="whiteboard-canvas"
      className="grid min-h-0 flex-1 auto-rows-min grid-cols-1 gap-4 overflow-y-auto p-4 md:grid-cols-2"
    >
      {crossedOnly ? (
        <Text variant="dim" className="md:col-span-2">
          {CROSSED_ONLY_NOTE}
        </Text>
      ) : null}
      {ZONES.map((zone) => (
        <section
          key={zone.id}
          aria-label={zone.label}
          className="flex min-h-0 flex-col gap-2"
        >
          <div className="flex items-baseline justify-between gap-2">
            <SectionLabel>{zone.label}</SectionLabel>
            {zone.id === "crossed_off" && zones.crossed_off.length > 0 ? (
              <Text variant="micro">
                {zones.crossed_off.length} crossed off
              </Text>
            ) : null}
          </div>
          <ZoneCards cards={zones[zone.id]} />
        </section>
      ))}
    </div>
  );
}

function MobileSection({
  label,
  cards,
}: {
  label: string;
  cards: BoardCard[];
}) {
  return (
    <section aria-label={label} className="flex flex-col gap-2">
      <SectionLabel>{label}</SectionLabel>
      <ZoneCards cards={cards} />
    </section>
  );
}

/**
 * Mobile: a deliberate reduction of the board — Today, This week, a collapsed
 * backlog and Crossed off. No canvas control, no drag, no colour override.
 */
function MobileBoardList({
  zones,
  crossedOnly,
}: {
  zones: Record<BoardZone, BoardCard[]>;
  crossedOnly: boolean;
}) {
  const [backlogOpen, setBacklogOpen] = useState(false);

  return (
    <div
      data-testid="whiteboard-mobile-list"
      className="flex min-h-0 flex-1 flex-col overflow-y-auto"
    >
      <div className="flex flex-col gap-5 p-4">
        {crossedOnly ? <Text variant="dim">{CROSSED_ONLY_NOTE}</Text> : null}
        <MobileSection label="Today" cards={zones.today} />
        <MobileSection label="This week" cards={zones.this_week} />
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
              <ZoneCards cards={zones.someday} />
            </div>
          ) : null}
        </section>
        <MobileSection label="Crossed off" cards={zones.crossed_off} />
      </div>
    </div>
  );
}

/**
 * `tasks.whiteboard`: the warm paper board from the one board read. It
 * self-fetches (`useWhiteboard`) because the idle home has no Assistant
 * payload; Ticket 1 is read-only, so there are no actions to invoke.
 */
export function WhiteboardView({
  payload,
}: ViewComponentProps<WhiteboardViewPayload>) {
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

  const zones = board?.zones ?? EMPTY_ZONES;
  const counts = board?.counts ?? EMPTY_COUNTS;
  const crossedOnly =
    counts.crossed_off > 0 &&
    ZONES.every((zone) => zone.id === "crossed_off" || counts[zone.id] === 0);

  if (ZONES.every((zone) => counts[zone.id] === 0)) {
    return (
      <div
        data-testid="whiteboard-view"
        className="flex min-h-0 flex-1 flex-col"
      >
        <EmptyBoard />
      </div>
    );
  }

  return (
    <div data-testid="whiteboard-view" className="flex min-h-0 flex-1 flex-col">
      {isMobile ? (
        <MobileBoardList zones={zones} crossedOnly={crossedOnly} />
      ) : (
        <BoardCanvas zones={zones} crossedOnly={crossedOnly} />
      )}
    </div>
  );
}
