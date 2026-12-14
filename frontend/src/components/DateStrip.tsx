import { useEffect, useState } from "react";
import { formatLocalDate, todayLocalIso } from "../lib/dates";

interface Props {
  entryDates: Set<string>;
  selectedDate: string;
  onSelect: (date: string) => void;
  /** When true, all dates are clickable regardless of entryDates */
  allNavigable?: boolean;
  /** Called with the Monday of the week currently on screen, on mount and on change. */
  onVisibleWeekChange?: (weekStartIso: string) => void;
  /** The user-local today. Defaults to the real clock. */
  today?: string;
}

function getWeekDates(centerDate: string): string[] {
  const center = new Date(centerDate + "T12:00:00");
  const day = center.getDay();
  const monday = new Date(center);
  monday.setDate(center.getDate() - ((day + 6) % 7));

  const dates: string[] = [];
  for (let i = 0; i < 7; i++) {
    const d = new Date(monday);
    d.setDate(monday.getDate() + i);
    dates.push(formatLocalDate(d));
  }
  return dates;
}

function shiftWeek(centerDate: string, direction: number): string {
  const d = new Date(centerDate + "T12:00:00");
  d.setDate(d.getDate() + direction * 7);
  return formatLocalDate(d);
}

function dayOfMonth(dateStr: string): number {
  return new Date(dateStr + "T12:00:00").getDate();
}

export function DateStrip({
  entryDates,
  selectedDate,
  onSelect,
  allNavigable,
  onVisibleWeekChange,
  today,
}: Props) {
  return (
    <DateStripWeek
      key={selectedDate}
      entryDates={entryDates}
      selectedDate={selectedDate}
      onSelect={onSelect}
      allNavigable={allNavigable}
      onVisibleWeekChange={onVisibleWeekChange}
      today={today}
    />
  );
}

function DateStripWeek({
  entryDates,
  selectedDate,
  onSelect,
  allNavigable = false,
  onVisibleWeekChange,
  today: todayProp,
}: Props) {
  const today = todayProp ?? todayLocalIso();
  const [weekCenter, setWeekCenter] = useState(selectedDate);
  const weekDates = getWeekDates(weekCenter);
  const weekStartIso = weekDates[0];

  useEffect(() => {
    onVisibleWeekChange?.(weekStartIso);
  }, [weekStartIso, onVisibleWeekChange]);

  function handleClick(date: string) {
    const hasEntry = entryDates.has(date);
    const isToday = date === today;
    const isClickable = allNavigable || isToday || hasEntry;

    if (date === selectedDate && date !== today) {
      onSelect(today);
      return;
    }

    if (isClickable) {
      onSelect(date);
    }
  }

  function bubbleClasses(date: string): string {
    const isToday = date === today;
    const isSelected = date === selectedDate;
    const hasEntry = entryDates.has(date);
    const isClickable = allNavigable || isToday || hasEntry;

    const base =
      "w-11 h-11 shrink-0 rounded-full flex items-center justify-center text-body-sm transition-colors duration-120";

    if (isSelected && isToday) {
      return `${base} bg-bg-button-primary text-text-oncard-dark font-semibold cursor-pointer`;
    }
    if (isSelected && !isToday) {
      return `${base} bg-accent-umber text-text-oncard-dark font-semibold cursor-pointer`;
    }
    if (isToday) {
      return `${base} bg-bg-button-primary text-text-oncard-dark font-semibold cursor-pointer`;
    }
    if (hasEntry) {
      return `${base} bg-accent-gold-pale text-text-dim cursor-pointer hover:bg-accent-gold-soft`;
    }
    return `${base} text-text-dim ${isClickable ? "cursor-pointer" : "cursor-default"}`;
  }

  function handleKeyDown(e: React.KeyboardEvent, date: string) {
    const idx = weekDates.indexOf(date);
    if (e.key === "ArrowLeft" && idx > 0) {
      const prev = weekDates[idx - 1];
      const el = document.querySelector(
        `[data-testid="date-${prev}"]`,
      ) as HTMLElement;
      el?.focus();
    } else if (e.key === "ArrowRight" && idx < weekDates.length - 1) {
      const next = weekDates[idx + 1];
      const el = document.querySelector(
        `[data-testid="date-${next}"]`,
      ) as HTMLElement;
      el?.focus();
    } else if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      handleClick(date);
    }
  }

  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 mb-4">
      <button
        onClick={() => setWeekCenter(shiftWeek(weekCenter, -1))}
        className="hidden md:inline-flex min-h-11 min-w-11 items-center justify-center text-text-dim hover:text-text-primary text-base"
        aria-label="Previous week"
      >
        &larr;
      </button>

      <div
        className="flex gap-1 overflow-x-auto md:overflow-visible scrollbar-none"
        role="group"
        aria-label="Date navigator"
      >
        {weekDates.map((date) => (
          <button
            key={date}
            data-date={date}
            data-testid={`date-${date}`}
            onClick={() => handleClick(date)}
            onKeyDown={(e) => handleKeyDown(e, date)}
            className={bubbleClasses(date)}
            tabIndex={date === selectedDate ? 0 : -1}
            aria-label={`${new Date(date + "T12:00:00").toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" })}${entryDates.has(date) ? " (has entry)" : ""}`}
            aria-current={date === selectedDate ? "date" : undefined}
          >
            {dayOfMonth(date)}
          </button>
        ))}
      </div>

      <button
        onClick={() => setWeekCenter(shiftWeek(weekCenter, 1))}
        className="hidden md:inline-flex min-h-11 min-w-11 items-center justify-center text-text-dim hover:text-text-primary text-base"
        aria-label="Next week"
      >
        &rarr;
      </button>

      {selectedDate !== today && (
        <button
          onClick={() => onSelect(today)}
          className="ml-auto inline-flex min-h-11 items-center text-body-sm text-accent-umber font-medium hover:underline"
        >
          &larr; Back to today
        </button>
      )}
    </div>
  );
}
