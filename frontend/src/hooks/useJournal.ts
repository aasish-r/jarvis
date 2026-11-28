import { useCallback, useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  acceptJournalPrompt,
  chooseJournalNote,
  extractEntry,
  getEntry,
  listJournalNotes,
  listJournalPrompts,
  saveEntry,
} from "../api/journal";
import {
  approvePendingAction,
  rejectPendingAction,
  undoAction,
} from "../api/conversation";
import { todayLocalIso } from "../lib/dates";
import type {
  JournalNotesResponse,
  JournalPromptsResponse,
} from "../types/journal";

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
  const queryClient = useQueryClient();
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

  const refresh = useCallback(async () => {
    const entry = await getEntry(date);
    setExtractionStatus(entry.extraction_status);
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
      // The read adds margin notes and prompts; show them without a reload.
      await queryClient.invalidateQueries({
        queryKey: ["journal-margin", date],
      });
    } finally {
      setExtracting(false);
    }
  }, [text, save, date, refresh, queryClient]);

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

const MARGIN_POLL_MS = 15_000;

/**
 * The day's margin notes. They change only after a server read: no refetch on
 * typing or focus, only a slow poll on today and a look after each save.
 */
export function useJournalNotes(date: string, live: boolean) {
  return useQuery<JournalNotesResponse>({
    queryKey: ["journal-margin", date, "notes"],
    queryFn: () => listJournalNotes(date),
    refetchInterval: live ? MARGIN_POLL_MS : false,
    refetchOnWindowFocus: false,
    retry: false,
  });
}

/** The day's open prompts; same refresh rule as the notes. */
export function useJournalPrompts(date: string, live: boolean) {
  return useQuery<JournalPromptsResponse>({
    queryKey: ["journal-margin", date, "prompts"],
    queryFn: () => listJournalPrompts(date),
    refetchInterval: live ? MARGIN_POLL_MS : false,
    refetchOnWindowFocus: false,
    retry: false,
  });
}

/** Accept a prompt: the asked line to append, and the prompt leaves the list. */
export function useAcceptPrompt(date: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (promptId: string) => {
      const res = await acceptJournalPrompt(promptId);
      return { promptId, line: res.line };
    },
    onSuccess: ({ promptId }) => {
      queryClient.setQueryData<JournalPromptsResponse>(
        ["journal-margin", date, "prompts"],
        (old) =>
          old
            ? { ...old, prompts: old.prompts.filter((p) => p.id !== promptId) }
            : old,
      );
    },
  });
}

export type NoteAction =
  | { kind: "undo"; actionId: string }
  | { kind: "approve"; pendingId: string }
  | { kind: "reject"; pendingId: string }
  | { kind: "choose"; noteId: string; choiceId: string };

/** One margin tap. The server derives the note's new state; we re-read it. */
export function useNoteAction(date: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (action: NoteAction) => {
      switch (action.kind) {
        case "undo":
          return undoAction(action.actionId);
        case "approve":
          return approvePendingAction(action.pendingId);
        case "reject":
          return rejectPendingAction(action.pendingId);
        case "choose":
          return chooseJournalNote(action.noteId, action.choiceId);
      }
    },
    onSettled: () =>
      queryClient.invalidateQueries({
        queryKey: ["journal-margin", date, "notes"],
      }),
  });
}
