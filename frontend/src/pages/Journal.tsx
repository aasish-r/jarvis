import { useEffect, useRef } from "react";
import { useJournal } from "../hooks/useJournal";

export function Journal() {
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
  } = useJournal();
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const dismissTimer = useRef<ReturnType<typeof setTimeout>>(null);

  const today = new Date();
  const dateLabel = today
    .toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric" })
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
    if (saveStatus === "saving") return "Autosaving…";
    if (saveStatus === "saved" && lastSaved) {
      const ago = Math.floor((Date.now() - lastSaved.getTime()) / 60000);
      return ago < 1 ? "Saved just now" : `Saved · ${ago}m ago`;
    }
    return "";
  }

  if (loading) {
    return (
      <div>
        <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-6">{dateLabel}</p>
        <p className="text-text-dim text-sm italic">Loading…</p>
      </div>
    );
  }

  return (
    <div>
      <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-6">{dateLabel}</p>

      <h1 className="font-serif text-[22px] font-normal text-text-primary leading-[1.2] tracking-tight mb-8">
        How was today?
      </h1>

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
          {extracting ? "Thinking…" : "Save & extract"}
        </button>
      </div>

      {extractResult && extractResult.count > 0 && (
        <button
          onClick={dismissExtractResult}
          className="mt-3 text-sm text-accent-gold hover:underline"
        >
          Jarvis found {extractResult.count} thing{extractResult.count > 1 ? "s" : ""} to review →
        </button>
      )}
    </div>
  );
}
