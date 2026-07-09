import { todayLocalIso } from "../lib/dates";
import { DateStrip } from "./DateStrip";

interface Props {
  selectedDate: string;
  onSelectDate: (date: string) => void;
}

function todayDate(): string {
  return todayLocalIso();
}

export function PlannerHeader({ selectedDate, onSelectDate }: Props) {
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
