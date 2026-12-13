import { formatBoardDate } from "../../lib/dates";
import { type BoardZones } from "../../types/whiteboard";
import { Button, Heading, Text, cn } from "../../ui";
import { NOTHING_TODAY_NOTE } from "./constants";

/**
 * Mockup D's board header: serif title, date, honest counts and the one
 * scheduling action. The counts are the truth about the board, never a score.
 */
export function BoardHeader({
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
