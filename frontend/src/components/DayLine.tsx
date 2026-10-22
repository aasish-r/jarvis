import type { DayLine as DayLineData } from "../types/coaching";
import { useDayLine } from "../hooks/useCoaching";
import { Text } from "../ui";

/**
 * The web day line (#199): one quiet line of coach state, no card, no
 * drill-down, hidden entirely at zero.
 *
 * The server composes the line; this component never derives a count, a free
 * window or a comparison of its own. `DayLineText` is the pure half so the
 * hide-at-zero rule is testable without a query client.
 */
export function DayLineText({
  line,
}: {
  line: DayLineData | null | undefined;
}) {
  if (!line || line.zero || !line.line) return null;
  return (
    <Text
      as="p"
      variant="muted"
      className="text-text-muted"
      data-testid="coaching-day-line"
    >
      {line.line}
    </Text>
  );
}

export function DayLine({ date }: { date?: string }) {
  const { data } = useDayLine(date);
  return <DayLineText line={data ?? null} />;
}
