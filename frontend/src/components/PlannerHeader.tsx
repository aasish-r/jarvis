import { todayLocalIso } from "../lib/dates";
import { DateStrip } from "./DateStrip";

interface Props {
  selectedDate: string;
  onSelectDate: (date: string) => void;
  onStartFocus?: () => void;
  hasRunningFocus?: boolean;
  isStartingFocus?: boolean;
  startFocusError?: boolean;
}

function todayDate(): string {
  return todayLocalIso();
}

export function PlannerHeader({
  selectedDate,
  onSelectDate,
  onStartFocus,
  hasRunningFocus = false,
  isStartingFocus = false,
  startFocusError = false,
}: Props) {
  const today = todayDate();

  return (
    <div className="sticky top-0 z-10 bg-bg-page px-4 py-3 border-b border-border-subtle">
      <h1 className="font-serif text-[22px] font-normal text-text-primary leading-[1.2] tracking-tight mb-2">
        Planner
      </h1>

      <DateStrip
        entryDates={new Set<string>()}
        selectedDate={selectedDate}
        onSelect={onSelectDate}
        allNavigable
      />

      {selectedDate === today && !hasRunningFocus && onStartFocus && (
        <div className="mt-2 flex items-center gap-2">
          <button
            type="button"
            onClick={onStartFocus}
            disabled={isStartingFocus}
            className="rounded-md bg-bg-button-primary px-3 py-1.5 text-[11px] font-medium text-text-oncard-dark transition-colors hover:bg-accent-gold disabled:cursor-wait disabled:opacity-60"
          >
            {isStartingFocus ? "Starting focus..." : "Start focus"}
          </button>
          {startFocusError && (
            <span className="text-[11px] text-accent-red">
              Couldn&apos;t start focus. Try again.
            </span>
          )}
        </div>
      )}

      {selectedDate !== today && (
        <button
          onClick={() => onSelectDate(today)}
          className="text-[11px] text-accent-gold font-medium hover:underline"
        >
          &larr; Back to today
        </button>
      )}
    </div>
  );
}
