import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";
import { extractEntry, getEntry, saveEntry } from "../api/journal";
import { todayLocalIso } from "../lib/dates";

function todayDate(): string {
  return todayLocalIso();
}

export function useJournal(selectedDate?: string) {
  const date = selectedDate ?? todayDate();
  const isToday = date === todayDate();
  const queryClient = useQueryClient();

  const [text, setText] = useState("");
  const [saveStatus, setSaveStatus] = useState<"idle" | "saving" | "saved">(
    "idle",
  );
  const [lastSaved, setLastSaved] = useState<Date | null>(null);
  const [extracting, setExtracting] = useState(false);
  const [extractResult, setExtractResult] = useState<{ count: number } | null>(
    null,
  );
  const [loading, setLoading] = useState(true);
  const [extractionStatus, setExtractionStatus] = useState<string>("pending");
  const [wordCount, setWordCount] = useState(0);
  const timerRef = useRef<ReturnType<typeof setTimeout>>(null);

  useEffect(() => {
    let cancelled = false;
    getEntry(date)
      .then((entry) => {
        if (cancelled) return;
        setText(entry.text);
        setExtractionStatus(entry.extraction_status);
        const words = entry.text.trim().split(/\s+/).filter(Boolean).length;
        setWordCount(words);
      })
      .catch(() => {})
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
      setLoading(true);
      setText("");
      setSaveStatus("idle");
      setLastSaved(null);
      setExtractResult(null);
      setExtractionStatus("pending");
      setWordCount(0);
    };
  }, [date]);

  const save = useCallback(
    async (content: string) => {
      if (!isToday) return;
      setSaveStatus("saving");
      await saveEntry(date, content);
      setSaveStatus("saved");
      setLastSaved(new Date());
    },
    [date, isToday],
  );

  const handleChange = useCallback(
    (content: string) => {
      if (!isToday) return;
      setText(content);
      setSaveStatus("idle");
      if (timerRef.current) clearTimeout(timerRef.current);
      timerRef.current = setTimeout(() => save(content), 3000);
    },
    [save, isToday],
  );

  const extract = useCallback(async () => {
    if (!isToday || text.trim().length === 0) return;
    await save(text);
    setExtracting(true);
    setExtractResult(null);
    try {
      const result = await extractEntry(date);
      setExtractResult({ count: result.suggestion_count });
      queryClient.invalidateQueries({ queryKey: ["suggestions"] });
      queryClient.invalidateQueries({ queryKey: ["suggestionsCount"] });
    } finally {
      setExtracting(false);
    }
  }, [text, save, date, isToday, queryClient]);

  const dismissExtractResult = useCallback(() => setExtractResult(null), []);

  return {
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
  };
}
