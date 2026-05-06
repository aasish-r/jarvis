import { useEffect, useRef, useState } from "react";
import { DateStrip } from "../components/DateStrip";
import { useEntryDates } from "../hooks/useEntryDates";
import { useJournal } from "../hooks/useJournal";

function todayDate(): string {
  return new Date().toISOString().slice(0, 10);
}

function weekRange(centerDate: string): { from: string; to: string } {
  const center = new Date(centerDate + "T12:00:00");
  const from = new Date(center);
  from.setDate(center.getDate() - 28);
  const to = new Date(center);
  to.setDate(center.getDate() + 7);
  return {
    from: from.toISOString().slice(0, 10),
    to: to.toISOString().slice(0, 10),
  };
}

export function Journal() {
  const [selectedDate, setSelectedDate] = useState(todayDate());
  const { from, to } = weekRange(selectedDate);
  const { entryDates } = useEntryDates(from, to);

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
    if (saveStatus === "saved" && lastSaved) {
      const ago = Math.floor((Date.now() - lastSaved.getTime()) / 60000);
      return ago < 1 ? "Saved just now" : `Saved · ${ago}m ago`;
    }
    return "";
  }

  function extractionLabel(): string {
    if (extractionStatus === "extracted") return "extracted";
    if (extractionStatus === "failed") return "extraction failed";
    return "not extracted";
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
      />

      <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-6">
        {dateLabel}
      </p>

      <div className="flex items-center gap-2 mb-8">
        <h1 className="font-serif text-[22px] font-normal text-text-primary leading-[1.2] tracking-tight">
          {isToday ? "How was today?" : "That day"}
        </h1>
        {!isToday && (
          <span className="text-[10px] text-text-muted bg-bg-chip px-2 py-0.5 rounded-full">
            read-only
          </span>
        )}
      </div>

      {isToday ? (
        <textarea
          ref={textareaRef}
          value={text}
          onChange={(e) => handleChange(e.target.value)}
          placeholder="Start writing…"
          className="w-full min-h-[280px] bg-transparent font-serif text-[15px] text-text-secondary leading-[1.7] placeholder:text-text-dim placeholder:italic resize-y focus:outline-none"
        />
      ) : (
        <div className="w-full min-h-[280px] font-serif text-[15px] text-text-secondary leading-[1.7] whitespace-pre-wrap">
          {text || (
            <span className="text-text-dim italic">No entry for this day.</span>
          )}
        </div>
      )}

      <div className="border-t border-border-default mt-4 pt-4 flex items-center justify-between">
        <p className="text-[11px] text-text-dim">{statusText()}</p>
        {isToday ? (
          <button
            onClick={extract}
            disabled={extracting || text.trim().length === 0}
            className="px-4 py-2 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md hover:bg-bg-button-primary-hover active:bg-bg-button-primary-active disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {extracting ? "Thinking…" : "Extract insights"}
          </button>
        ) : (
          <p className="text-[11px] text-text-dim">{extractionLabel()}</p>
        )}
      </div>

      {extractResult && extractResult.count > 0 && (
        <button
          onClick={dismissExtractResult}
          className="mt-3 text-sm text-accent-gold hover:underline"
        >
          Jarvis found {extractResult.count} thing
          {extractResult.count > 1 ? "s" : ""} to review →
        </button>
      )}
    </div>
  );
}
