interface Props {
  /** ISO date (YYYY-MM-DD) currently selected. */
  selectedDate: string;
  /** ISO date for "today". Used to cap the picker so future dates are inert. */
  today: string;
  onSelect: (isoDate: string) => void;
}

import { formatLocalDate } from "../lib/dates";

function shiftDays(isoDate: string, days: number): string {
  const d = new Date(isoDate + "T12:00:00");
  d.setDate(d.getDate() + days);
  return formatLocalDate(d);
}

export function MealDatePicker({ selectedDate, today, onSelect }: Props) {
  const isToday = selectedDate === today;
  const prevDay = shiftDays(selectedDate, -1);
  const nextDay = shiftDays(selectedDate, 1);
  const canGoForward = nextDay <= today;

  function handleInputChange(e: React.ChangeEvent<HTMLInputElement>) {
    const value = e.target.value;
    if (!value) return;
    if (value > today) {
      onSelect(today);
      return;
    }
    onSelect(value);
  }

  return (
    <div className="flex items-center gap-2">
      <button
        type="button"
        onClick={() => onSelect(prevDay)}
        aria-label="Previous day"
        className="text-text-dim hover:text-text-primary text-sm leading-none px-1"
      >
        &larr;
      </button>
      <input
        type="date"
        value={selectedDate}
        max={today}
        onChange={handleInputChange}
        aria-label="Pick meal date"
        className="bg-transparent border border-border-subtle rounded px-2 py-1 text-[11px] text-text-secondary focus:outline-none focus:border-accent-gold"
      />
      <button
        type="button"
        onClick={() => canGoForward && onSelect(nextDay)}
        disabled={!canGoForward}
        aria-label="Next day"
        className="text-text-dim hover:text-text-primary text-sm leading-none px-1 disabled:opacity-30 disabled:cursor-not-allowed"
      >
        &rarr;
      </button>
      {!isToday && (
        <button
          type="button"
          onClick={() => onSelect(today)}
          className="ml-1 text-[11px] text-accent-gold font-medium hover:underline"
        >
          Back to today
        </button>
      )}
    </div>
  );
}
