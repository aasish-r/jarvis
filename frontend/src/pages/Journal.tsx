import { useRef } from "react";
import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { DailyReflection } from "../components/DailyReflection";
import { DailyDigest } from "../components/DailyDigest";
import { DayLine } from "../components/DayLine";
import { JournalCalendar } from "../components/JournalCalendar";
import { MonthlyReflection } from "../components/MonthlyReflection";
import { WeeklyReflection } from "../components/WeeklyReflection";
import { WeeklyReviewCoach } from "../components/WeeklyReviewCoach";
import {
  getDailyReflection,
  getMonthlyReflection,
  getMonthlyReflectionHistory,
  getWeeklySummary,
} from "../api/journal";
import { getHistory as getWeeklySummaryHistory } from "../api/weekly-summary";
import { useJournal } from "../hooks/useJournal";
import { formatLocalDate, todayLocalIso } from "../lib/dates";
import { queryKeys } from "../lib/queryKeys";
import { Heading, SectionLabel } from "../ui";

function todayDate(): string {
  return todayLocalIso();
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

function previousMonthStart(date: string): string {
  const selected = new Date(`${date}T12:00:00`);
  return formatLocalDate(
    new Date(selected.getFullYear(), selected.getMonth() - 1, 1),
  );
}

function weekEnd(weekStart: string): string {
  const end = new Date(`${weekStart}T12:00:00`);
  end.setDate(end.getDate() + 6);
  return formatLocalDate(end);
}

function followingMonthStart(monthStart: string): string {
  const month = new Date(`${monthStart}T12:00:00`);
  return formatLocalDate(
    new Date(month.getFullYear(), month.getMonth() + 1, 1),
  );
}

export function Journal() {
  const today = todayDate();
  const [searchParams, setSearchParams] = useSearchParams();
  const requestedDate = searchParams.get("date");
  const selectedDate =
    requestedDate && isValidIsoDate(requestedDate) ? requestedDate : today;
  const { data: reflections } = useQuery({
    queryKey: queryKeys.journal.reflections(selectedDate),
    queryFn: async () => {
      const daily = await getDailyReflection(selectedDate);
      const weekly =
        new Date(`${selectedDate}T12:00:00`).getDay() === 0
          ? await getWeeklySummary(weekStart(selectedDate))
          : null;
      const monthly =
        new Date(`${selectedDate}T12:00:00`).getDate() === 1
          ? await getMonthlyReflection(previousMonthStart(selectedDate))
          : null;
      return { daily, weekly, monthly };
    },
  });
  const { data: weeklyHistory = [] } = useQuery({
    queryKey: queryKeys.journal.weeklySummaries(),
    queryFn: getWeeklySummaryHistory,
  });
  const { data: monthlyHistory = [] } = useQuery({
    queryKey: queryKeys.journal.monthlyReflections(),
    queryFn: getMonthlyReflectionHistory,
  });
  const weeklyDates = new Set(
    weeklyHistory.map((reflection) => weekEnd(reflection.week_start)),
  );
  const monthlyDates = new Set(
    monthlyHistory.map((reflection) =>
      followingMonthStart(reflection.month_start),
    ),
  );

  const {
    text,
    loading,
    saveStatus,
    lastSaved,
    extracting,
    handleChange,
    extract,
    isToday,
    extractionStatus,
    wordCount,
    date,
  } = useJournal(selectedDate);

  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const displayDate = new Date(date + "T12:00:00");
  const dateLabel = displayDate
    .toLocaleDateString("en-US", {
      weekday: "long",
      month: "long",
      day: "numeric",
    })
    .toUpperCase();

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
    if (extractionStatus === "stale") return "needs refresh";
    if (extractionStatus === "failed") return "extraction failed";
    return "not extracted";
  }

  const manualExtractionLabel =
    extractionStatus === "failed" ? "Retry extraction" : "Extract now";
  // A manual extraction is a full rebuild, so it is safe at any hour of any
  // day; the button only needs text and something left to rebuild.
  const canManuallyExtract =
    text.trim().length > 0 &&
    ["pending", "stale", "failed"].includes(extractionStatus);

  function setSelectedDate(next: string) {
    const nextParams = new URLSearchParams(searchParams);
    if (next === today) nextParams.delete("date");
    else nextParams.set("date", next);
    setSearchParams(nextParams, { replace: false });
  }

  if (loading) {
    return (
      <div>
        <JournalCalendar
          selectedDate={selectedDate}
          weeklyDates={weeklyDates}
          monthlyDates={monthlyDates}
          onSelect={setSelectedDate}
        />
        <SectionLabel as="p" className="mb-6">
          {dateLabel}
        </SectionLabel>
        <p className="text-text-dim text-sm italic">Loading…</p>
      </div>
    );
  }

  return (
    <div className="max-w-[640px] mx-auto">
      <div className="mb-4">
        <DayLine date={selectedDate} />
      </div>
      <JournalCalendar
        selectedDate={selectedDate}
        weeklyDates={weeklyDates}
        monthlyDates={monthlyDates}
        onSelect={setSelectedDate}
      />

      <SectionLabel as="p" className="mb-6">
        {dateLabel}
      </SectionLabel>

      <div className="flex items-center gap-2 mb-8">
        <Heading variant="hero" as="h1" className="font-normal">
          {isToday ? "How was today?" : "How was that day?"}
        </Heading>
      </div>

      <textarea
        ref={textareaRef}
        value={text}
        onChange={(e) => handleChange(e.target.value)}
        placeholder="Start writing…"
        className="w-full min-h-[280px] bg-transparent font-serif text-prose text-text-secondary placeholder:text-text-dim placeholder:italic resize-y focus:outline-none"
      />

      <div className="border-t border-border-default mt-4 pt-4 flex items-center justify-between">
        <p className="text-label text-text-dim">{statusText()}</p>
        {canManuallyExtract && (
          <button
            onClick={extract}
            disabled={extracting}
            className="text-xs text-accent-gold hover:underline disabled:cursor-not-allowed disabled:opacity-50"
          >
            {extracting
              ? "Thinking…"
              : isToday
                ? "Extract insights"
                : manualExtractionLabel}
          </button>
        )}
      </div>

      {!isToday && (
        <p className="mt-3 text-label text-text-dim">{extractionLabel()}</p>
      )}

      {reflections?.daily && <DailyReflection reflection={reflections.daily} />}
      <div className="mt-8">
        <DailyDigest date={selectedDate} />
      </div>
      {reflections?.weekly && (
        <WeeklyReflection reflection={reflections.weekly} />
      )}
      <div className="mt-8">
        <WeeklyReviewCoach weeklyMoment={Boolean(reflections?.weekly)} />
      </div>
      {reflections?.monthly && (
        <MonthlyReflection reflection={reflections.monthly} />
      )}
    </div>
  );
}
