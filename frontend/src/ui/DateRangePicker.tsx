import { useCallback, useEffect, useRef, useState } from "react";
import { cn } from "./cn";
import { Button } from "./Button";
import { IconButton } from "./IconButton";
import { Popover } from "./Popover";
import { Drawer } from "./Drawer";
import { Text } from "./Text";

/**
 * A half-open local-date window `[after, before)`. Dates are `YYYY-MM-DD` in
 * the user's local calendar. A single day `D` is `{ after: D, before: D + 1 }`.
 */
export interface DateRange {
  after: string | null;
  before: string | null;
}

export interface DateRangePreset {
  id: string;
  label: string;
  after: string | null;
  before: string | null;
}

export interface DateRangePickerProps {
  value: DateRange;
  onChange: (value: DateRange) => void;
  /** Optional extra notification when the user clears the range. */
  onClear?: () => void;
  presets?: DateRangePreset[];
  /** Trigger label, e.g. "Due". */
  label: string;
  /** Force the active trigger styling even when no range is set. */
  active?: boolean;
}

const EMPTY_DATE_RANGE: DateRange = { after: null, before: null };

const MONTHS_SHORT = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
];
const MONTHS_LONG = [
  "January",
  "February",
  "March",
  "April",
  "May",
  "June",
  "July",
  "August",
  "September",
  "October",
  "November",
  "December",
];
const WEEKDAYS = ["M", "T", "W", "T", "F", "S", "S"];
const MOBILE_QUERY = "(max-width: 767px)";

function parseIso(iso: string): Date {
  const [year, month, day] = iso.split("-").map(Number);
  return new Date(year, month - 1, day, 12);
}

function formatIso(date: Date): string {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function addDaysIso(iso: string, days: number): string {
  const date = parseIso(iso);
  date.setDate(date.getDate() + days);
  return formatIso(date);
}

function todayIso(): string {
  return formatIso(new Date());
}

function monthOf(iso: string): Date {
  const date = parseIso(iso);
  return new Date(date.getFullYear(), date.getMonth(), 1);
}

function monthLabel(month: Date): string {
  return `${MONTHS_LONG[month.getMonth()]} ${month.getFullYear()}`;
}

function shortLabel(iso: string): string {
  const date = parseIso(iso);
  return `${MONTHS_SHORT[date.getMonth()]} ${date.getDate()}`;
}

/** The inclusive last day of a half-open window. */
function endInclusive(range: DateRange): string | null {
  return range.before ? addDaysIso(range.before, -1) : null;
}

function formatRange(range: DateRange): string | null {
  const end = endInclusive(range);
  if (range.after && end) {
    return range.after === end
      ? shortLabel(range.after)
      : `${shortLabel(range.after)} – ${shortLabel(end)}`;
  }
  if (range.after) return `From ${shortLabel(range.after)}`;
  if (end) return `Until ${shortLabel(end)}`;
  return null;
}

function hasAnyDate(range: DateRange): boolean {
  return Boolean(range.after || range.before);
}

interface Cell {
  iso: string;
  inMonth: boolean;
}

function buildMonthCells(month: Date): Cell[] {
  const first = new Date(month.getFullYear(), month.getMonth(), 1);
  const leading = (first.getDay() + 6) % 7;
  const start = new Date(month.getFullYear(), month.getMonth(), 1 - leading);
  return Array.from({ length: 42 }, (_, index) => {
    const date = new Date(
      start.getFullYear(),
      start.getMonth(),
      start.getDate() + index,
    );
    return {
      iso: formatIso(date),
      inMonth: date.getMonth() === month.getMonth(),
    };
  });
}

function useIsMobile(): boolean {
  const [isMobile, setIsMobile] = useState(() =>
    typeof window !== "undefined" && typeof window.matchMedia === "function"
      ? window.matchMedia(MOBILE_QUERY).matches
      : false,
  );

  useEffect(() => {
    if (
      typeof window === "undefined" ||
      typeof window.matchMedia !== "function"
    ) {
      return;
    }
    const query = window.matchMedia(MOBILE_QUERY);
    const handleChange = () => setIsMobile(query.matches);
    handleChange();
    query.addEventListener?.("change", handleChange);
    return () => query.removeEventListener?.("change", handleChange);
  }, []);

  return isMobile;
}

export function DateRangePicker({
  value,
  onChange,
  onClear,
  presets,
  label,
  active = false,
}: DateRangePickerProps) {
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState<DateRange | null>(null);
  const [viewMonth, setViewMonth] = useState(() => monthOf(todayIso()));
  const isMobile = useIsMobile();
  const triggerRef = useRef<HTMLButtonElement>(null);

  const close = useCallback(() => setOpen(false), []);

  function toggleOpen() {
    if (!open) {
      setDraft(
        hasAnyDate(value) ? { after: value.after, before: value.before } : null,
      );
      setViewMonth(monthOf(value.after ?? value.before ?? todayIso()));
    }
    setOpen(!open);
  }

  useEffect(() => {
    if (!open || !isMobile) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") close();
    };
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [open, isMobile, close]);

  function selectDay(iso: string) {
    setDraft((current) => {
      if (!current || (current.after && current.before)) {
        return { after: iso, before: null };
      }
      const start = current.after ?? iso;
      const earlier = iso < start ? iso : start;
      const later = iso < start ? start : iso;
      return { after: earlier, before: addDaysIso(later, 1) };
    });
  }

  function applyRange(next: DateRange) {
    onChange(next);
    close();
  }

  function applyDraft() {
    if (!draft?.after || !draft.before) return;
    applyRange({ after: draft.after, before: draft.before });
  }

  function clear() {
    setDraft(null);
    onChange(EMPTY_DATE_RANGE);
    onClear?.();
    close();
  }

  function dayClass(cell: Cell): string {
    const after = draft?.after ?? null;
    const end = draft ? endInclusive(draft) : null;
    const isEdge = cell.iso === after || cell.iso === end;
    const inRange =
      Boolean(after && end) &&
      cell.iso > (after as string) &&
      cell.iso < (end as string);
    const isToday = cell.iso === todayIso();

    return cn(
      "flex items-center justify-center rounded-md text-xs transition-colors",
      isMobile ? "h-10 w-10" : "h-9 w-9",
      isEdge
        ? "bg-bg-button-primary text-text-oncard-dark hover:bg-bg-button-primary-hover"
        : inRange
          ? "bg-accent-gold-pale text-text-primary hover:bg-accent-gold-soft"
          : cell.inMonth
            ? "text-text-secondary hover:bg-bg-chip"
            : "text-text-disabled hover:bg-bg-chip",
      isToday && !isEdge && !inRange && "border border-accent-gold",
    );
  }

  const cells = buildMonthCells(viewMonth);
  const triggerRange = formatRange(value);
  const triggerText = triggerRange ?? label;
  const isActive = active || triggerRange !== null;
  const hasSelection = Boolean(
    draft?.after || draft?.before || hasAnyDate(value),
  );
  const canApply = Boolean(draft?.after && draft.before);

  const panel = (
    <div className="select-none">
      {presets && presets.length > 0 ? (
        <div className="mb-3 flex flex-wrap gap-1.5">
          {presets.map((preset) => (
            <Button
              key={preset.id}
              variant="ghost"
              size="sm"
              onClick={() =>
                applyRange({ after: preset.after, before: preset.before })
              }
            >
              {preset.label}
            </Button>
          ))}
        </div>
      ) : null}

      <div className="mb-2 flex items-center justify-between">
        <IconButton
          label="Previous month"
          onClick={() =>
            setViewMonth(
              (month) => new Date(month.getFullYear(), month.getMonth() - 1, 1),
            )
          }
        >
          ‹
        </IconButton>
        <Text variant="body-strong">{monthLabel(viewMonth)}</Text>
        <IconButton
          label="Next month"
          onClick={() =>
            setViewMonth(
              (month) => new Date(month.getFullYear(), month.getMonth() + 1, 1),
            )
          }
        >
          ›
        </IconButton>
      </div>

      <div className="mb-1 grid grid-cols-7 gap-1">
        {WEEKDAYS.map((weekday, index) => (
          <span
            key={`${weekday}-${index}`}
            aria-hidden="true"
            className="text-center text-micro font-medium uppercase tracking-label text-text-dim"
          >
            {weekday}
          </span>
        ))}
      </div>

      <div className="grid grid-cols-7 gap-1" role="group" aria-label={label}>
        {cells.map((cell) => {
          const after = draft?.after ?? null;
          const end = draft ? endInclusive(draft) : null;
          const selected =
            cell.iso === after ||
            cell.iso === end ||
            (Boolean(after && end) &&
              cell.iso > (after as string) &&
              cell.iso < (end as string));
          return (
            <button
              key={cell.iso}
              type="button"
              data-date={cell.iso}
              aria-label={cell.iso}
              aria-pressed={selected}
              onClick={() => selectDay(cell.iso)}
              className={dayClass(cell)}
            >
              {parseIso(cell.iso).getDate()}
            </button>
          );
        })}
      </div>

      <div className="mt-3 flex items-center justify-between gap-2 border-t border-border-subtle pt-3">
        <Text variant="label">
          {formatRange(draft ?? EMPTY_DATE_RANGE) ?? "Any date"}
        </Text>
        <div className="flex gap-2">
          <Button
            variant="ghost"
            size="sm"
            onClick={clear}
            disabled={!hasSelection}
          >
            Clear
          </Button>
          <Button size="sm" onClick={applyDraft} disabled={!canApply}>
            Apply
          </Button>
        </div>
      </div>
    </div>
  );

  return (
    <>
      <Button
        ref={triggerRef}
        variant={isActive ? "gold-outline" : "ghost"}
        size="sm"
        aria-label={label}
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={toggleOpen}
      >
        {triggerText}
      </Button>
      <Popover
        open={open && !isMobile}
        onClose={close}
        anchorRef={triggerRef}
        role="dialog"
        padded={false}
        width={288}
        className="p-3"
      >
        {panel}
      </Popover>
      <Drawer open={open && isMobile} onClose={close} title={label}>
        {panel}
      </Drawer>
    </>
  );
}
