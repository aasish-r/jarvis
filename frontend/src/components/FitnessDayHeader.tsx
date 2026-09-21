import { DateStrip } from "./DateStrip";
import { FitnessHeader } from "./FitnessHeader";
import { formatDayHeading } from "../lib/dates";

interface Props {
  selectedDate: string;
  today: string;
  onSelectDate: (date: string) => void;
  entryDates: Set<string>;
  onVisibleWeekChange?: (weekStartIso: string) => void;
  /** One-line digest for the selected day, e.g. "1,840 kcal eaten · 1 workout". */
  digest?: string | null;
}

export function FitnessDayHeader({
  selectedDate,
  today,
  onSelectDate,
  entryDates,
  onVisibleWeekChange,
  digest,
}: Props) {
  return (
    <div
      className="sticky top-0 z-10 bg-bg-page border-b border-border-subtle mb-6"
      data-testid="fitness-day-header"
    >
      <FitnessHeader />
      <DateStrip
        entryDates={entryDates}
        selectedDate={selectedDate}
        onSelect={onSelectDate}
        allNavigable
        onVisibleWeekChange={onVisibleWeekChange}
        today={today}
      />
      <p className="-mt-2 pb-3 text-sm text-text-muted">
        <span className="font-medium text-text-primary">
          {formatDayHeading(selectedDate, today)}
        </span>
        {digest ? <span> · {digest}</span> : null}
      </p>
    </div>
  );
}
