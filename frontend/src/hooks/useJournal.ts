import { useCallback, useEffect, useRef, useState } from "react";
import { extractEntry, getEntry, saveEntry } from "../api/journal";
import { todayLocalIso } from "../lib/dates";

function todayDate(): string {
  return todayLocalIso();
}

export function useJournal(selectedDate?: string) {
  const date = selectedDate ?? todayDate();
  const isToday = date === todayDate();

  const [text, setText] = useState("");
  const [saveStatus, setSaveStatus] = useState<"idle" | "saving" | "saved">(
    "idle",
  );
  const [lastSaved, setLastSaved] = useState<Date | null>(null);
  const [extracting, setExtracting] = useState(false);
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
      setExtractionStatus("pending");
      setWordCount(0);
    };
  }, [date]);

  const save = useCallback(
    async (content: string) => {
      setSaveStatus("saving");
      await saveEntry(date, content);
      setSaveStatus("saved");
      setLastSaved(new Date());
    },
    [date],
  );

  const handleChange = useCallback(
    (content: string) => {
      setText(content);
      setSaveStatus("idle");
      // Any edit diverges from the extracted snapshot, so the entry is stale
      // until the next successful run — exactly the server's rule. Without this
      // the rebuild button stayed hidden after editing an already-extracted day.
      setExtractionStatus("stale");
      if (timerRef.current) clearTimeout(timerRef.current);
      timerRef.current = setTimeout(() => save(content), 3000);
    },
    [save],
  );

  const extract = useCallback(async () => {
    if (text.trim().length === 0) return;
    await save(text);
    setExtracting(true);
    try {
      await extractEntry(date);
      // The rebuild returns only a count; re-read the entry so the status and
      // the button reflect what the run actually did.
      const entry = await getEntry(date);
      setExtractionStatus(entry.extraction_status);
    } finally {
      setExtracting(false);
    }
  }, [text, save, date]);

  return {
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
  };
}
