import { useCallback, useEffect, useRef, useState } from "react";
import { extractEntry, getEntry, saveEntry, undoReceipt } from "../api/journal";
import { todayLocalIso } from "../lib/dates";
import type { AutoAddedReceipt, ReceiptUndoResponse } from "../types/journal";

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
  const [undoing, setUndoing] = useState(false);
  const [loading, setLoading] = useState(true);
  const [extractionStatus, setExtractionStatus] = useState<string>("pending");
  // The active extraction receipt's created-record summary. The journal read is
  // the only source of truth for it, so every refresh replaces it wholesale.
  const [autoAdded, setAutoAdded] = useState<AutoAddedReceipt | null>(null);
  const [wordCount, setWordCount] = useState(0);
  const timerRef = useRef<ReturnType<typeof setTimeout>>(null);

  useEffect(() => {
    let cancelled = false;
    getEntry(date)
      .then((entry) => {
        if (cancelled) return;
        setText(entry.text);
        setExtractionStatus(entry.extraction_status);
        setAutoAdded(entry.auto_added ?? null);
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
      setAutoAdded(null);
      setWordCount(0);
    };
  }, [date]);

  const refresh = useCallback(async () => {
    const entry = await getEntry(date);
    setExtractionStatus(entry.extraction_status);
    setAutoAdded(entry.auto_added ?? null);
    return entry;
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
      // The rebuild returns only a count; re-read the entry so the status, the
      // button and the receipt line reflect what the run actually did.
      await refresh();
    } finally {
      setExtracting(false);
    }
  }, [text, save, date, refresh]);

  const undoAutoAdded =
    useCallback(async (): Promise<ReceiptUndoResponse | null> => {
      const receipt = autoAdded;
      if (!receipt) return null;
      setUndoing(true);
      try {
        const result = await undoReceipt(receipt.receipt_id);
        // The receipt line is server state: re-read it rather than assuming the
        // undo removed everything (the response may report kept/missing items).
        await refresh();
        return result;
      } finally {
        setUndoing(false);
      }
    }, [autoAdded, refresh]);

  return {
    text,
    loading,
    saveStatus,
    lastSaved,
    extracting,
    undoing,
    autoAdded,
    handleChange,
    extract,
    undoAutoAdded,
    isToday,
    extractionStatus,
    wordCount,
    date,
  };
}
