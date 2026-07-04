import { useMemo, useState } from "react";
import { ProgressSidePanel } from "./ProgressSidePanel";
import {
  buildMonthGrid,
  isFutureDate,
  monthWindow,
} from "../lib/progressCalendar";
import type {
  ProgressFront,
  TransformationCalendarResponse,
} from "../types/api";

interface Props {
  response: TransformationCalendarResponse;
  monthIso?: string;
  onMonthChange?: (monthIso: string) => void;
}

function monthLabel(monthIso: string): string {
  const base = monthIso.slice(0, 7);
  const [year, month] = base.split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, 1)).toLocaleDateString(undefined, {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  });
}

function shiftMonth(monthIso: string, delta: number): string {
  const base = monthIso.slice(0, 7);
  const [year, month] = base.split("-").map(Number);
  const next = new Date(Date.UTC(year, month - 1 + delta, 1));
  return `${next.getUTCFullYear()}-${String(next.getUTCMonth() + 1).padStart(2, "0")}`;
}

function getGoalEmoji(icon: string): string {
  switch (icon) {
    case "dumbbell":
      return "🏋️";
    case "briefcase":
      return "💼";
    case "wallet":
      return "💰";
    case "book":
      return "📚";
    case "flag":
      return "🎯";
    default:
      return "📌";
  }
}

function dateLabel(date: string): string {
  return new Date(`${date}T00:00:00Z`).toLocaleDateString(undefined, {
    month: "long",
    day: "numeric",
    year: "numeric",
    timeZone: "UTC",
  });
}



const dayTypeClasses = (type: string) => {
  switch (type) {
    case "deep":
      return "bg-purple-100/60 text-purple-700 border-purple-200/50";
    case "build":
      return "bg-emerald-100/60 text-emerald-700 border-emerald-200/50";
    case "maintain":
      return "bg-amber-100/60 text-amber-700 border-amber-200/50";
    case "recover":
      return "bg-blue-100/60 text-blue-700 border-blue-200/50";
    default:
      return "bg-bg-chip text-text-dim border-border-subtle";
  }
};

export function ProgressTransformationCalendar({
  response,
  monthIso,
  onMonthChange,
}: Props) {
  const defaultMonth =
    response.goal?.start_date?.slice(0, 7) ??
    new Date().toISOString().slice(0, 7);
  const visibleMonth = monthIso ?? defaultMonth;
  const grid = useMemo(() => buildMonthGrid(visibleMonth), [visibleMonth]);
  const daysByDate = useMemo(
    () => new Map(response.days.map((day) => [day.date, day])),
    [response.days],
  );
  const frontsById = useMemo(
    () => new Map(response.fronts.map((front) => [front.id, front])),
    [response.fronts],
  );
  const [selectedDate, setSelectedDate] = useState<string | null>(null);

  const selectedDay = selectedDate
    ? (daysByDate.get(selectedDate) ?? null)
    : null;
  const today = new Date().toISOString().slice(0, 10);
  const { start, end } = monthWindow(visibleMonth);
  const monthDays = grid.filter(Boolean).length;

  return (
    <section className="max-w-[1100px] mx-auto">
      <div className="flex flex-col lg:flex-row gap-6 items-start">
        {/* Left Column: Calendar */}
        <div className="flex-1 min-w-0 w-full">
          <div className="flex items-start justify-between gap-3 mb-6">
            <div>
              <p className="text-[9px] uppercase tracking-[0.14em] text-text-dim mb-1">
                Progress
              </p>
              <h1
                aria-label={monthLabel(visibleMonth)}
                className="font-serif text-[22px] font-normal text-text-primary leading-[1.15] tracking-tight"
              >
                {monthLabel(visibleMonth)}
              </h1>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => onMonthChange?.(shiftMonth(visibleMonth, -1))}
                className="rounded-full border border-border-default px-3 py-1 text-[11px] text-text-muted hover:text-text-primary hover:border-accent-gold transition-colors"
              >
                Prev
              </button>
              <button
                type="button"
                onClick={() => onMonthChange?.(shiftMonth(visibleMonth, 1))}
                className="rounded-full border border-border-default px-3 py-1 text-[11px] text-text-muted hover:text-text-primary hover:border-accent-gold transition-colors"
              >
                Next
              </button>
            </div>
          </div>

          <div className="mb-5 flex flex-wrap gap-2 text-[10px] uppercase tracking-[0.12em] text-text-dim bg-bg-card/45 border border-border-subtle rounded-xl px-4 py-2">
            <span>{response.summary.days_with_proof} days with proof</span>
            <span>•</span>
            <span>{response.summary.multi_front_days} multi-front days</span>
            <span>•</span>
            <span>{response.summary.recovery_days} recovery days</span>
            <span>•</span>
            <span>
              {response.summary.protected_focus_minutes} protected minutes
            </span>
          </div>

          <div className="grid grid-cols-7 gap-2 rounded-2xl border border-border-subtle bg-bg-card/60 p-3">
            {grid.map((date, index) => {
              if (!date) {
                return (
                  <div
                    key={`blank-${index}`}
                    className="min-h-[76px] rounded-lg border border-dashed border-border-subtle bg-bg-chip/40"
                    aria-hidden="true"
                  />
                );
              }

              const day = daysByDate.get(date);
              const future = isFutureDate(date, today);
              const fronts: ProgressFront[] = day
                ? (day.front_ids
                    .map((frontId) => frontsById.get(frontId))
                    .filter(Boolean) as ProgressFront[])
                : [];
              const isSelected = selectedDate === date;

              return (
                <button
                  key={date}
                  type="button"
                  disabled={future}
                  onClick={() => {
                    if (!future) setSelectedDate(date);
                  }}
                  className={`relative min-h-[76px] rounded-lg border p-2 text-left transition-all ${
                    future
                      ? "border-dashed border-border-subtle bg-bg-chip/30 text-text-dim"
                      : isSelected
                        ? "border-accent-gold ring-2 ring-accent-gold/20 bg-bg-edit"
                        : day
                          ? "border-border-default bg-bg-card hover:border-accent-gold"
                          : "border-border-subtle bg-bg-chip/55 hover:border-accent-gold/60"
                  }`}
                  aria-label={dateLabel(date)}
                >
                  <div className="flex items-start justify-between gap-2">
                    <span className="text-[11px] text-text-secondary font-medium">
                      {new Date(`${date}T00:00:00Z`).getUTCDate()}
                    </span>
                    {day?.day_type && (
                      <span className={`rounded-full border px-1.5 py-0.5 text-[8px] uppercase tracking-wider font-semibold ${dayTypeClasses(day.day_type)}`}>
                        {day.day_type}
                      </span>
                    )}
                  </div>

                  {day && (
                    <div className="mt-2 flex items-center gap-1.5">
                      {fronts.slice(0, 3).map((front) => (
                        <span
                          key={front.id}
                          className="flex h-4.5 w-4.5 items-center justify-center rounded-full border border-border-default bg-bg-chip text-[10px] shadow-sm"
                          title={front.name}
                        >
                          {getGoalEmoji(front.icon)}
                        </span>
                      ))}
                      {day.front_ids.length > 3 && (
                        <span className="text-[9px] text-text-dim font-semibold">
                          +{day.front_ids.length - 3}
                        </span>
                      )}
                    </div>
                  )}



                  {day?.caption && (
                    <p className="mt-2 line-clamp-2 text-[11px] leading-snug text-text-secondary">
                      {day.caption}
                    </p>
                  )}
                </button>
              );
            })}
          </div>

          <div className="mt-3 flex items-center justify-between text-[10px] uppercase tracking-[0.12em] text-text-dim">
            <span>
              {start} → {end}
            </span>
            <span>{monthDays} cells</span>
          </div>
        </div>

        {/* Right Column: Dynamic Side Panel */}
        <div className="w-full lg:w-[350px] shrink-0">
          <ProgressSidePanel
            day={selectedDay}
            fronts={response.fronts}
            goalId={response.goal?.id ?? null}
            onClose={() => setSelectedDate(null)}
          />
        </div>
      </div>
    </section>
  );
}
