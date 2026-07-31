import { useEffect, useRef } from "react";
import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { DateStrip } from "../components/DateStrip";
import { DailyReflection } from "../components/DailyReflection";
import { WeeklyReflection } from "../components/WeeklyReflection";
import { getDailyReflection, getWeeklySummary } from "../api/journal";
import { useEntryDates } from "../hooks/useEntryDates";
import { useJournal } from "../hooks/useJournal";
import { formatLocalDate, todayLocalIso } from "../lib/dates";

function todayDate(): string {
  return todayLocalIso();
}

function weekRange(centerDate: string): { from: string; to: string } {
  const center = new Date(centerDate + "T12:00:00");
  const from = new Date(center);
  from.setDate(center.getDate() - 28);
  const to = new Date(center);
  to.setDate(center.getDate() + 7);
  return {
    from: formatLocalDate(from),
    to: formatLocalDate(to),
  };
}

function isValidIsoDate(value: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const parsed = new Date(`${value}T12:00:00`);
  return !Number.isNaN(parsed.getTime()) && formatLocalDate(parsed) === value;
}

function weekStart(date: string): string {
  const selected = new Date(`${date}T12:00:00`);
  selected.setDate(selected.getDate() - ((selected.getDay() + 6) % 7));
  return formatLocalDate(selected);
}

export function Journal() {
  const today = todayDate();
  const [searchParams, setSearchParams] = useSearchParams();
  const requestedDate = searchParams.get("date");
  const selectedDate =
    requestedDate && isValidIsoDate(requestedDate) ? requestedDate : today;
  const { from, to } = weekRange(selectedDate);
  const { entryDates } = useEntryDates(from, to);
  const { data: reflections } = useQuery({
    queryKey: ["journal-reflections", selectedDate],
    queryFn: async () => {
      const daily = await getDailyReflection(selectedDate);
      const weekly =
        new Date(`${selectedDate}T12:00:00`).getDay() === 0
          ? await getWeeklySummary(weekStart(selectedDate))
          : null;
      return { daily, weekly };
    },
  });

  const {
    text,
    loading,
    saveStatus,
    lastSaved,
    extracting,
    extractResult,
    handleChange,
    extract,
    dismissExtractResult,
    isToday,
    extractionStatus,
    wordCount,
    date,
  } = useJournal(selectedDate);

  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const dismissTimer = useRef<ReturnType<typeof setTimeout>>(null);

  const displayDate = new Date(date + "T12:00:00");
  const dateLabel = displayDate
    .toLocaleDateString("en-US", {
      weekday: "long",
      month: "long",
      day: "numeric",
    })
    .toUpperCase();

  useEffect(() => {
    if (extractResult && extractResult.count > 0) {
      if (dismissTimer.current) clearTimeout(dismissTimer.current);
      dismissTimer.current = setTimeout(dismissExtractResult, 8000);
    }
    return () => {
      if (dismissTimer.current) clearTimeout(dismissTimer.current);
    };
  }, [extractResult, dismissExtractResult]);

  function statusText(): string {
    if (!isToday) {
      const formatted = displayDate.toLocaleDateString("en-US", {
        month: "long",
        day: "numeric",
        year: "numeric",
      });
      return `${formatted} · ${wordCount} word${wordCount !== 1 ? "s" : ""}`;
    }
    if (saveStatus === "saving") return "Autosaving…";
    if (saveStatus === "saved" && lastSaved) return "Saved";
    return "";
  }

  function extractionLabel(): string {
    if (extractionStatus === "extracted") return "extracted";
    if (extractionStatus === "failed") return "extraction failed";
    return "not extracted";
  }

  function setSelectedDate(next: string) {
    const nextParams = new URLSearchParams(searchParams);
    if (next === today) nextParams.delete("date");
    else nextParams.set("date", next);
    setSearchParams(nextParams, { replace: false });
  }

  if (loading) {
    return (
      <div>
        <DateStrip
          entryDates={entryDates}
          selectedDate={selectedDate}
          onSelect={setSelectedDate}
        />
        <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-6">
          {dateLabel}
        </p>
        <p className="text-text-dim text-sm italic">Loading…</p>
      </div>
    );
  }

  return (
    <div className="max-w-[640px] mx-auto">
      <DateStrip
        entryDates={entryDates}
        selectedDate={selectedDate}
        onSelect={setSelectedDate}
        allNavigable
      />

      <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-6">
        {dateLabel}
      </p>

      <div className="flex items-center gap-2 mb-8">
        <h1 className="font-serif text-[22px] font-normal text-text-primary leading-[1.2] tracking-tight">
          {isToday ? "How was today?" : "How was that day?"}
        </h1>
      </div>

      <textarea
        ref={textareaRef}
        value={text}
        onChange={(e) => handleChange(e.target.value)}
        placeholder="Start writing…"
        className="w-full min-h-[280px] bg-transparent font-serif text-[15px] text-text-secondary leading-[1.7] placeholder:text-text-dim placeholder:italic resize-y focus:outline-none"
      />

      <div className="border-t border-border-default mt-4 pt-4 flex items-center justify-between">
        <p className="text-[11px] text-text-dim">{statusText()}</p>
        <button
          onClick={extract}
          disabled={extracting || text.trim().length === 0}
          className="px-4 py-2 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md hover:bg-bg-button-primary-hover active:bg-bg-button-primary-active disabled:opacity-50 disabled:cursor-not-allowed"
        >
          {extracting ? "Thinking…" : "Extract insights"}
        </button>
      </div>

      {!isToday && (
        <p className="mt-3 text-[11px] text-text-dim">{extractionLabel()}</p>
      )}

      {extractResult && extractResult.count > 0 && (
        <button
          onClick={dismissExtractResult}
          className="mt-3 text-sm text-accent-gold hover:underline"
        >
          Jarvis found {extractResult.count} thing
          {extractResult.count > 1 ? "s" : ""} to review →
        </button>
      )}

      {reflections?.daily && (
        <DailyReflection reflection={reflections.daily} />
      )}
      {reflections?.weekly && (
        <WeeklyReflection reflection={reflections.weekly} />
      )}
    </div>
  );
}
