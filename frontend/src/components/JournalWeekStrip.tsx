import { useEffect, useRef, useState } from "react";
import { useEntryDates } from "../hooks/useEntryDates";
import { addDays, mondayOf, todayLocalIso } from "../lib/dates";
import {
  Button,
  ChevronLeftIcon,
  ChevronRightIcon,
  IconButton,
  Popover,
  Text,
} from "../ui";

interface Props {
  selectedDate: string;
  onSelect: (date: string) => void;
}

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

function parse(iso: string): Date {
  return new Date(`${iso}T12:00:00`);
}

function monthLabel(iso: string): string {
  return parse(iso).toLocaleDateString("en-US", {
    month: "long",
    year: "numeric",
  });
}

function dayLabel(iso: string, hasEntry: boolean): string {
  const label = parse(iso).toLocaleDateString("en-US", {
    weekday: "long",
    month: "long",
    day: "numeric",
  });
  return hasEntry ? `${label}, has an entry` : label;
}

function firstOfMonth(iso: string): string {
  return `${iso.slice(0, 7)}-01`;
}

function shiftMonth(first: string, by: number): string {
  const d = parse(first);
  d.setDate(1);
  d.setMonth(d.getMonth() + by);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-01`;
}

/** The six-or-fewer Monday-first weeks of a month, as ISO dates (nulls pad). */
function monthCells(first: string): (string | null)[] {
  const lead = (parse(first).getDay() + 6) % 7;
  const days = new Date(
    parse(first).getFullYear(),
    parse(first).getMonth() + 1,
    0,
  ).getDate();
  return [
    ...Array.from({ length: lead }, () => null),
    ...Array.from({ length: days }, (_, i) => addDays(first, i)),
  ];
}

/**
 * The Journal's day picker: the selected day's Monday-to-Sunday week, a dot on
 * each day with an entry, week arrows, Today, and a "December 2026" button that
 * opens a month to jump through. There is no month grid on the page.
 */
export function JournalWeekStrip({ selectedDate, onSelect }: Props) {
  const today = todayLocalIso();
  const start = mondayOf(selectedDate);
  const days = Array.from({ length: 7 }, (_, i) => addDays(start, i));
  const { entryDates } = useEntryDates(days[0], days[6]);

  const [open, setOpen] = useState(false);
  const [cursor, setCursor] = useState(firstOfMonth(selectedDate));
  const monthRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const cells = monthCells(cursor);
  const lastOfMonth = addDays(shiftMonth(cursor, 1), -1);
  const { entryDates: monthEntries } = useEntryDates(
    open ? cursor : start,
    open ? lastOfMonth : start,
  );

  // Focus moves into the month when it opens, to the selected day if shown.
  useEffect(() => {
    if (!open) return;
    const panel = panelRef.current;
    (
      panel?.querySelector<HTMLElement>('[aria-current="date"]') ??
      panel?.querySelector<HTMLElement>("button")
    )?.focus();
  }, [open]);

  function openMonth() {
    setCursor(firstOfMonth(selectedDate));
    setOpen(true);
  }

  function pick(iso: string) {
    setOpen(false);
    onSelect(iso);
    monthRef.current?.focus();
  }

  return (
    <section aria-label="Pick a day" className="mb-6">
      <div className="mb-2 flex flex-wrap items-center gap-1">
        <Button
          ref={monthRef}
          variant="quiet"
          aria-haspopup="dialog"
          aria-expanded={open}
          onClick={() => (open ? setOpen(false) : openMonth())}
          rightIcon={<span aria-hidden="true">▾</span>}
        >
          {monthLabel(days[3])}
        </Button>
        <span className="flex-1" />
        <IconButton
          label="Previous week"
          onClick={() => onSelect(addDays(selectedDate, -7))}
        >
          <ChevronLeftIcon />
        </IconButton>
        <Button
          variant="ghost"
          disabled={selectedDate === today}
          onClick={() => onSelect(today)}
        >
          Today
        </Button>
        <IconButton
          label="Next week"
          onClick={() => onSelect(addDays(selectedDate, 7))}
        >
          <ChevronRightIcon />
        </IconButton>
      </div>

      <ol className="grid grid-cols-7 gap-1">
        {days.map((iso, i) => {
          const selected = iso === selectedDate;
          const hasEntry = entryDates.has(iso);
          return (
            <li key={iso}>
              <Button
                variant={selected ? "secondary" : "quiet"}
                fullWidth
                aria-current={selected ? "date" : undefined}
                aria-label={dayLabel(iso, hasEntry)}
                data-testid={`journal-day-${iso}`}
                onClick={() => onSelect(iso)}
              >
                <span className="flex flex-col items-center py-1">
                  <Text variant="micro" tone="muted">
                    {WEEKDAYS[i]}
                  </Text>
                  <Text variant="body-strong" className="tabular-nums">
                    {parse(iso).getDate()}
                  </Text>
                  <span
                    aria-hidden="true"
                    data-testid={hasEntry ? "journal-day-dot" : undefined}
                    className={
                      hasEntry
                        ? "mt-0.5 size-1.5 rounded-full bg-accent-gold"
                        : "mt-0.5 size-1.5"
                    }
                  />
                </span>
              </Button>
            </li>
          );
        })}
      </ol>

      <Popover
        open={open}
        onClose={() => setOpen(false)}
        anchorRef={monthRef}
        panelRef={panelRef}
        role="dialog"
        width={340}
        padded={false}
        className="p-3"
      >
        <div aria-label="Jump to a date" className="flex flex-col gap-2">
          <div className="flex items-center justify-between">
            <IconButton
              label="Previous month"
              onClick={() => setCursor(shiftMonth(cursor, -1))}
            >
              <ChevronLeftIcon />
            </IconButton>
            <Text variant="body-strong">{monthLabel(cursor)}</Text>
            <IconButton
              label="Next month"
              onClick={() => setCursor(shiftMonth(cursor, 1))}
            >
              <ChevronRightIcon />
            </IconButton>
          </div>
          <div className="grid grid-cols-7 gap-0.5 text-center">
            {WEEKDAYS.map((d) => (
              <Text key={d} variant="micro" tone="muted">
                {d.slice(0, 2)}
              </Text>
            ))}
            {cells.map((iso, i) =>
              iso === null ? (
                <span key={`pad-${i}`} aria-hidden="true" />
              ) : (
                <Button
                  key={iso}
                  variant={iso === selectedDate ? "secondary" : "quiet"}
                  size="sm"
                  aria-label={dayLabel(iso, monthEntries.has(iso))}
                  aria-current={iso === selectedDate ? "date" : undefined}
                  data-testid={`journal-month-day-${iso}`}
                  onClick={() => pick(iso)}
                >
                  <span className="flex flex-col items-center tabular-nums">
                    {parse(iso).getDate()}
                    <span
                      aria-hidden="true"
                      className={
                        monthEntries.has(iso)
                          ? "size-1.5 rounded-full bg-accent-gold"
                          : "size-1.5"
                      }
                    />
                  </span>
                </Button>
              ),
            )}
          </div>
        </div>
      </Popover>
    </section>
  );
}
