import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { DayLine } from "../components/DayLine";
import { JournalEditor } from "../components/JournalEditor";
import { JournalMargin } from "../components/JournalMargin";
import { JournalReflections } from "../components/JournalReflections";
import { JournalWeekStrip } from "../components/JournalWeekStrip";
import { JournalPrompts } from "../components/JournalPrompts";
import { useRevealConversation } from "../components/conversationReveal";
import { WeeklyReviewCoach } from "../components/WeeklyReviewCoach";
import {
  getDailyReflection,
  getMonthlyReflection,
  getWeeklySummary,
} from "../api/journal";
import { useDateParam } from "../hooks/useDateParam";
import {
  useAcceptPrompt,
  useJournal,
  useJournalNotes,
  useJournalPrompts,
  useNoteAction,
} from "../hooks/useJournal";
import { seedComposer } from "../lib/composerSeed";
import { appendAskedLine } from "../lib/journalAskedLines";
import {
  discussReference,
  placeNotes,
  type PlacedNote,
} from "../lib/journalNotes";
import type { JournalPrompt } from "../types/journal";
import { formatLocalDate } from "../lib/dates";
import { queryKeys } from "../lib/queryKeys";
import { Button, Heading, SectionLabel, Text, useToast } from "../ui";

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
  const [pendingCursor, setPendingCursor] = useState<number | null>(null);
  const [pageWidth, pageRef] = useElementWidth();
  const sideBySide = pageWidth === null || pageWidth >= SIDE_BY_SIDE_MIN_WIDTH;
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
  const placed = placeNotes(text, notes);
  const [activeNoteId, setActiveNoteId] = useState<string | null>(null);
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

  // Discuss opens the rail and puts a reference to the note in the composer.
  // Nothing is sent: the owner says what to do and sends it.
  function discuss(target: PlacedNote) {
    revealConversation();
    seedComposer(discussReference(target));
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
        <JournalWeekStrip
          selectedDate={selectedDate}
          onSelect={setSelectedDate}
        />
        <SectionLabel as="p" className="mb-6">
          {dateLabel}
        </SectionLabel>
        <Text as="p" variant="dim" className="italic">
          Loading…
        </Text>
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
        <JournalWeekStrip
          selectedDate={selectedDate}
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
              placed={placed}
              activeNoteId={activeNoteId}
              onActive={setActiveNoteId}
            />
          </div>
          {sideBySide ? (
            <JournalMargin
              layout="column"
              placed={placed}
              activeNoteId={activeNoteId}
              onActive={setActiveNoteId}
              busy={noteAction.isPending}
              onAct={(a) => void actOnNote(a)}
              onDiscuss={discuss}
            />
          ) : null}
        </div>

        <div className="max-w-[640px] border-t border-border-default mt-4 pt-4 flex items-center justify-between">
          <Text as="p" variant="dim">
            {statusText()}
          </Text>
          {canManuallyExtract && (
            <Button
              variant="text"
              size="sm"
              onClick={() => void readEntry()}
              disabled={extracting}
            >
              {extracting ? "Thinking…" : "Read this entry"}
            </Button>
          )}
        </div>

        {!isToday && (
          <Text as="p" variant="dim" className="mt-3">
            {extractionLabel()}
          </Text>
        )}

        {entryEmpty ? null : <div className="mt-4">{promptList}</div>}

        {sideBySide ? null : (
          <JournalMargin
            layout="folded"
            placed={placed}
            activeNoteId={activeNoteId}
            onActive={setActiveNoteId}
            busy={noteAction.isPending}
            onAct={(a) => void actOnNote(a)}
            onDiscuss={discuss}
          />
        )}

        <JournalReflections
          daily={reflections?.daily}
          weekly={reflections?.weekly}
          monthly={reflections?.monthly}
        />
        <div className="mt-8">
          <WeeklyReviewCoach weeklyMoment={Boolean(reflections?.weekly)} />
        </div>
      </div>
    </div>
  );
}
