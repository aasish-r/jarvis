import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { DailyReflection } from "../components/DailyReflection";
import { DayLine } from "../components/DayLine";
import { JournalCalendar } from "../components/JournalCalendar";
import { JournalEditor } from "../components/JournalEditor";
import { JournalMargin } from "../components/JournalMargin";
import { JournalPrompts } from "../components/JournalPrompts";
import { useOptionalBoardCoachChannel } from "../components/BoardCoachContext";
import { useRevealConversation } from "../components/conversationReveal";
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
import { useDateParam } from "../hooks/useDateParam";
import {
  useAcceptPrompt,
  useJournal,
  useJournalNotes,
  useJournalPrompts,
  useNoteAction,
} from "../hooks/useJournal";
import { appendAskedLine } from "../lib/journalAskedLines";
import type { JournalNote, JournalPrompt } from "../types/journal";
import { formatLocalDate } from "../lib/dates";
import { queryKeys } from "../lib/queryKeys";
import { Heading, SectionLabel, useToast } from "../ui";

/** Entry (max 640) + gap (32) + margin (~250): the room a column needs. */
const SIDE_BY_SIDE_MIN_WIDTH = 920;

/**
 * Width the page itself has, so opening or collapsing the Conversation flips
 * the layout live. `null` until measured (or when there is no observer).
 */
function useElementWidth(): [number | null, (el: HTMLElement | null) => void] {
  const [el, setEl] = useState<HTMLElement | null>(null);
  const [width, setWidth] = useState<number | null>(null);
  useEffect(() => {
    if (!el || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver((entries) => {
      const entry = entries[entries.length - 1];
      if (entry) setWidth(entry.contentRect.width);
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, [el]);
  return [width, setEl];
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
  const [selectedDate, setSelectedDate] = useDateParam("allow-future");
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
  const toast = useToast();

  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const [lineTops, setLineTops] = useState<number[]>([]);
  const [pendingCursor, setPendingCursor] = useState<number | null>(null);
  const [pageWidth, pageRef] = useElementWidth();
  const sideBySide = pageWidth === null || pageWidth >= SIDE_BY_SIDE_MIN_WIDTH;
  const channel = useOptionalBoardCoachChannel();
  const revealConversation = useRevealConversation();
  const { data: notesData } = useJournalNotes(date, isToday);
  const { data: promptsData } = useJournalPrompts(date, isToday);
  const acceptPrompt = useAcceptPrompt(date);
  const noteAction = useNoteAction(date);
  const queryClient = useQueryClient();

  // The Assistant reads after a writing pause; look once after each save lands.
  // Typing itself never refetches, so nothing moves while the owner writes.
  useEffect(() => {
    if (!lastSaved) return;
    void queryClient.invalidateQueries({ queryKey: ["journal-margin", date] });
  }, [lastSaved, date, queryClient]);
  const notes = notesData?.notes ?? [];
  const prompts = (promptsData?.prompts ?? []).slice(0, 3);

  // The cursor goes on the empty line beneath a freshly written asked line.
  useEffect(() => {
    if (pendingCursor === null) return;
    const el = textareaRef.current;
    if (el) {
      el.focus();
      el.setSelectionRange(pendingCursor, pendingCursor);
    }
    // eslint-disable-next-line react-hooks/set-state-in-effect -- one-shot focus after the text lands
    setPendingCursor(null);
  }, [pendingCursor, text]);

  async function pickPrompt(prompt: JournalPrompt) {
    try {
      const { line } = await acceptPrompt.mutateAsync(prompt.id);
      const next = appendAskedLine(text, line);
      handleChange(next.text);
      setPendingCursor(next.cursor);
    } catch {
      toast({
        message: "Couldn't add that question. Try again.",
        tone: "danger",
      });
    }
  }

  function discuss(note: JournalNote) {
    // An ordinary Conversation turn that names the action and its line.
    revealConversation();
    void channel?.send(
      `Can we talk about "${note.label}"? It came from this line in my journal: "${note.source_line}".`,
    );
  }

  async function actOnNote(
    action: Parameters<typeof noteAction.mutateAsync>[0],
  ) {
    try {
      await noteAction.mutateAsync(action);
    } catch {
      toast({ message: "That didn't go through. Try again.", tone: "danger" });
    }
  }

  async function readEntry() {
    try {
      await extract();
    } catch {
      toast({
        message: "Couldn't read this entry. Try again.",
        tone: "danger",
      });
    }
  }

  const entryEmpty = text.trim().length === 0;
  const promptList = (
    <JournalPrompts
      prompts={prompts}
      busy={acceptPrompt.isPending}
      onPick={(p) => void pickPrompt(p)}
    />
  );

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

  // Today's entry is read automatically (the server refuses a manual read for
  // today), so the button exists only on past days.
  const canManuallyExtract =
    !isToday &&
    text.trim().length > 0 &&
    ["pending", "stale", "failed"].includes(extractionStatus);

  if (loading) {
    return (
      <div ref={pageRef}>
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
    <div ref={pageRef}>
      <div
        className={
          sideBySide && notes.length > 0
            ? "max-w-[920px] mx-auto"
            : "max-w-[640px] mx-auto"
        }
      >
        <div className="mb-4 max-w-[640px]">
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

        {entryEmpty ? <div className="mb-4">{promptList}</div> : null}

        <div className="flex gap-8">
          <div className="min-w-0 max-w-[640px] flex-1">
            <JournalEditor
              text={text}
              onChange={handleChange}
              textareaRef={textareaRef}
              onLineTops={setLineTops}
            />
          </div>
          {sideBySide ? (
            <JournalMargin
              layout="column"
              notes={notes}
              text={text}
              lineTops={lineTops}
              busy={noteAction.isPending}
              onAct={(a) => void actOnNote(a)}
              onDiscuss={discuss}
            />
          ) : null}
        </div>

        <div className="max-w-[640px] border-t border-border-default mt-4 pt-4 flex items-center justify-between">
          <p className="text-body-sm text-text-dim">{statusText()}</p>
          {canManuallyExtract && (
            <button
              onClick={() => void readEntry()}
              disabled={extracting}
              className="text-xs text-accent-umber hover:underline disabled:cursor-not-allowed disabled:opacity-50"
            >
              {extracting ? "Thinking…" : "Read this entry"}
            </button>
          )}
        </div>

        {!isToday && (
          <p className="mt-3 text-body-sm text-text-dim">{extractionLabel()}</p>
        )}

        {entryEmpty ? null : <div className="mt-4">{promptList}</div>}

        {sideBySide ? null : (
          <JournalMargin
            layout="folded"
            notes={notes}
            text={text}
            busy={noteAction.isPending}
            onAct={(a) => void actOnNote(a)}
            onDiscuss={discuss}
          />
        )}

        {reflections?.daily && (
          <DailyReflection reflection={reflections.daily} />
        )}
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
    </div>
  );
}
