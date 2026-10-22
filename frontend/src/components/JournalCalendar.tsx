import { useState } from "react";
import { formatLocalDate } from "../lib/dates";

interface Props {
  selectedDate: string;
  weeklyDates: Set<string>;
  monthlyDates: Set<string>;
  onSelect: (date: string) => void;
}

function parseDate(date: string) {
  return new Date(`${date}T12:00:00`);
}

type Reflection = "weekly" | "monthly";

function reflectionsFor(
  date: string,
  weeklyDates: Set<string>,
  monthlyDates: Set<string>,
): Reflection[] {
  return (["weekly", "monthly"] as const).filter((reflection) =>
    reflection === "weekly" ? weeklyDates.has(date) : monthlyDates.has(date),
  );
}

function dateLabel(date: Date, reflections: Reflection[]) {
  const label = date.toLocaleDateString("en-US", {
    weekday: "long",
    month: "long",
    day: "numeric",
    year: "numeric",
  });
  if (reflections.length === 0) return label;
  return `${label}, ${reflections.join(" and ")} reflection${reflections.length > 1 ? "s" : ""}`;
}

export function JournalCalendar({
  selectedDate,
  weeklyDates,
  monthlyDates,
  onSelect,
}: Props) {
  const [navigation, setNavigation] = useState(() => ({
    selectedDate,
    offset: 0,
  }));
  const selected = parseDate(selectedDate);
  const offset =
    navigation.selectedDate === selectedDate ? navigation.offset : 0;
  const month = new Date(
    selected.getFullYear(),
    selected.getMonth() + offset,
    1,
  );
  const firstWeekday = month.getDay();
  const days = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate();

  function changeMonth(delta: number) {
    setNavigation({ selectedDate, offset: offset + delta });
  }

  function moveFocus(date: Date, offset: number) {
    const next = new Date(
      date.getFullYear(),
      date.getMonth(),
      date.getDate() + offset,
    );
    const nextDate = formatLocalDate(next);
    if (
      next.getMonth() !== month.getMonth() ||
      next.getFullYear() !== month.getFullYear()
    ) {
      setNavigation({
        selectedDate,
        offset:
          (next.getFullYear() - selected.getFullYear()) * 12 +
          next.getMonth() -
          selected.getMonth(),
      });
      requestAnimationFrame(() =>
        document
          .querySelector<HTMLElement>(
            `[data-testid="journal-calendar-date-${nextDate}"]`,
          )
          ?.focus(),
      );
      return;
    }
    document
      .querySelector<HTMLElement>(
        `[data-testid="journal-calendar-date-${nextDate}"]`,
      )
      ?.focus();
  }

  return (
    <section className="rounded-md border border-border-subtle bg-bg-card p-4">
      <div className="mb-3 flex items-center justify-between">
        <button
          type="button"
          aria-label="Previous month"
          onClick={() => changeMonth(-1)}
          className="min-h-10 min-w-10 rounded-md hover:bg-bg-chip"
        >
          ←
        </button>
        <h2 className="font-serif text-xl text-text-primary">
          {month.toLocaleDateString("en-US", {
            month: "long",
            year: "numeric",
          })}
        </h2>
        <button
          type="button"
          aria-label="Next month"
          onClick={() => changeMonth(1)}
          className="min-h-10 min-w-10 rounded-md hover:bg-bg-chip"
        >
          →
        </button>
      </div>
      <div className="grid grid-cols-7 gap-1 text-center text-xs text-text-muted">
        {"SMTWTFS".split("").map((day, index) => (
          <span key={`${day}-${index}`}>{day}</span>
        ))}
      </div>
      <div className="mt-1 grid grid-cols-7 gap-1">
        {Array.from({ length: firstWeekday }, (_, index) => (
          <span key={`empty-${index}`} aria-hidden="true" />
        ))}
        {Array.from({ length: days }, (_, index) => {
          const date = new Date(
            month.getFullYear(),
            month.getMonth(),
            index + 1,
          );
          const iso = formatLocalDate(date);
          const reflections = reflectionsFor(iso, weeklyDates, monthlyDates);
          return (
            <button
              key={iso}
              type="button"
              data-testid={`journal-calendar-date-${iso}`}
              data-reflection={
                reflections.length ? reflections.join(" ") : undefined
              }
              aria-current={selectedDate === iso ? "date" : undefined}
              aria-label={dateLabel(date, reflections)}
              onClick={() => onSelect(iso)}
              onKeyDown={(event) => {
                const offsets: Record<string, number> = {
                  ArrowLeft: -1,
                  ArrowRight: 1,
                  ArrowUp: -7,
                  ArrowDown: 7,
                };
                if (offsets[event.key] !== undefined) {
                  event.preventDefault();
                  moveFocus(date, offsets[event.key]);
                }
              }}
              className={`relative min-h-10 rounded-md text-sm hover:bg-bg-chip focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-gold ${selectedDate === iso ? "bg-bg-edit ring-1 ring-accent-gold" : ""}`}
            >
              {date.getDate()}
              {reflections.length > 0 && (
                <span
                  aria-hidden="true"
                  className="absolute bottom-1 left-1/2 flex -translate-x-1/2 gap-0.5"
                >
                  {reflections.map((reflection) => (
                    <span
                      key={reflection}
                      className={`size-1.5 rounded-full ${reflection === "weekly" ? "bg-accent-gold" : "bg-text-dim"}`}
                    />
                  ))}
                </span>
              )}
            </button>
          );
        })}
      </div>
    </section>
  );
}
