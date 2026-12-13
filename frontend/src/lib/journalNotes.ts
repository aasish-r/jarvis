import type { JournalNote } from "../types/journal";

export interface PlacedNote {
  note: JournalNote;
  /** Index of the entry line the note was taken from. */
  line: number;
  /** 1-based number in the margin. */
  n: number;
}

/** Index of the line a note was taken from (first exact match, else substring). */
export function noteLineIndex(text: string, note: JournalNote): number {
  const lines = text.split("\n").map((line) => line.trim());
  const target = note.source_line.trim();
  const exact = lines.indexOf(target);
  if (exact >= 0) return exact;
  const partial = lines.findIndex((line) => line && target.includes(line));
  return partial >= 0 ? partial : lines.length - 1;
}

/** The notes in entry order (then oldest first), numbered 1..n. */
export function placeNotes(text: string, notes: JournalNote[]): PlacedNote[] {
  return notes
    .map((note, order) => ({ note, line: noteLineIndex(text, note), order }))
    .sort((a, b) => a.line - b.line || a.order - b.order)
    .map(({ note, line }, i) => ({ note, line, n: i + 1 }));
}

/** The reference Discuss puts in the Conversation's composer. Nothing is sent. */
export function discussReference(placed: PlacedNote): string {
  const { note, n } = placed;
  return `Let's talk about note ${n}: ${note.label}\nFrom "${note.source_line}" (note id ${note.id})\n`;
}
