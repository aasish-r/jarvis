import { useCallback, useEffect, useRef, useState } from "react";
import { extractEntry, getEntry, saveEntry } from "../api/journal";

function todayDate(): string {
  return new Date().toISOString().slice(0, 10);
}

export function useJournal() {
  const [text, setText] = useState("");
  const [saveStatus, setSaveStatus] = useState<"idle" | "saving" | "saved">("idle");
  const [lastSaved, setLastSaved] = useState<Date | null>(null);
  const [extracting, setExtracting] = useState(false);
  const [extractResult, setExtractResult] = useState<{ count: number } | null>(null);
  const [loading, setLoading] = useState(true);
  const timerRef = useRef<ReturnType<typeof setTimeout>>(null);
  const date = todayDate();

  useEffect(() => {
    getEntry(date)
      .then((entry) => setText(entry.text))
      .catch(() => {})
      .finally(() => setLoading(false));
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
      if (timerRef.current) clearTimeout(timerRef.current);
      timerRef.current = setTimeout(() => save(content), 3000);
    },
    [save],
  );

  const extract = useCallback(async () => {
    if (text.trim().length === 0) return;
    await save(text);
    setExtracting(true);
    setExtractResult(null);
    try {
      const result = await extractEntry(date);
      setExtractResult({ count: result.suggestions_created });
    } finally {
      setExtracting(false);
    }
  }, [text, save, date]);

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
  };
}
