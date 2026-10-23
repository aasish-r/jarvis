import { LifeAreaChip, SectionLabel, Text, cn } from "../ui";
import type { BoardCard, BoardZone } from "../types/whiteboard";

/**
 * Automatic zone tint. Ticket 1 tints by zone only (warm paper); the four-swatch
 * `note_color` override lands with #221. These are design tokens, never hex.
 */
const ZONE_TINT: Record<BoardZone, string> = {
  // Butter: today's commitment reads warmest.
  today: "border-accent-gold-soft bg-accent-gold-pale",
  // Sand: near-term, a shade calmer.
  this_week: "border-border-default bg-bg-chip",
  // Cream: the backlog is paper, not a warning.
  someday: "border-border-subtle bg-bg-page",
  // Faded: witnessed, not scored.
  crossed_off: "border-border-subtle bg-bg-rail opacity-80",
};

/** A `HH:MM` local done time from the contract's ISO timestamp. */
function formatDoneTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const hours = String(date.getHours()).padStart(2, "0");
  const minutes = String(date.getMinutes()).padStart(2, "0");
  return `${hours}:${minutes}`;
}

function carriedLabel(days: number): string {
  return days === 1 ? "carried 1 day" : `carried ${days} days`;
}

/**
 * One board card: a Task rendered as a warm sticky. Read-only in Ticket 1 —
 * there are no controls on the card; drag and cross-off land with #220.
 */
export function WhiteboardCard({ card }: { card: BoardCard }) {
  const crossedOff = card.zone === "crossed_off";
  return (
    <article
      data-testid={`whiteboard-card-${card.task_id}`}
      className={cn(
        "flex flex-col gap-1.5 rounded-lg border p-3",
        ZONE_TINT[card.zone],
        card.added_by === "assistant" && "border-dashed",
      )}
    >
      <div className="flex items-center justify-between gap-2">
        <SectionLabel>{card.reference}</SectionLabel>
        {card.added_by === "assistant" ? (
          // Provenance is never colour-only (#218 D3): a small paper "tape".
          <span
            className="h-1 w-8 rounded-sm bg-accent-gold-soft"
            title="Added by Jarvis"
            aria-label="Added by Jarvis"
          />
        ) : null}
      </div>
      <Text
        as="p"
        variant={crossedOff ? "muted" : "prose"}
        className={crossedOff ? "line-through" : undefined}
      >
        {card.title}
      </Text>
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <LifeAreaChip lifeArea={card.life_area} />
        {card.estimated_minutes !== null ? (
          <Text variant="micro">{card.estimated_minutes} min</Text>
        ) : null}
        {card.carried_days > 0 ? (
          <Text variant="micro">{carriedLabel(card.carried_days)}</Text>
        ) : null}
        {card.deferred_count > 0 ? (
          <Text variant="micro">moved {card.deferred_count}×</Text>
        ) : null}
        {crossedOff && card.completed_at ? (
          <Text variant="micro">
            crossed off {formatDoneTime(card.completed_at)}
          </Text>
        ) : null}
      </div>
    </article>
  );
}
