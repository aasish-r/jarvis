import { useLayoutEffect, useRef, useState } from "react";
import type { JournalNote } from "../types/journal";
import type { NoteAction } from "../hooks/useJournal";
import { Button, Text, cn } from "../ui";

export interface JournalMarginProps {
  notes: JournalNote[];
  /** The entry text, to find each note's source line. */
  text: string;
  /** Top of every entry line; present only in the side-by-side layout. */
  lineTops?: number[];
  /** `column` sits level with the lines; `folded` is one line under the editor. */
  layout: "column" | "folded";
  busy?: boolean;
  onAct(action: NoteAction): void;
  onDiscuss(note: JournalNote): void;
}

/** Index of the line a note was taken from (first exact match, else substring). */
function noteLineIndex(text: string, note: JournalNote): number {
  const lines = text.split("\n").map((line) => line.trim());
  const target = note.source_line.trim();
  const exact = lines.indexOf(target);
  if (exact >= 0) return exact;
  const partial = lines.findIndex((line) => line && target.includes(line));
  return partial >= 0 ? partial : lines.length - 1;
}

function NoteBody({
  note,
  busy,
  onAct,
  onDiscuss,
}: {
  note: JournalNote;
  busy?: boolean;
  onAct(action: NoteAction): void;
  onDiscuss(note: JournalNote): void;
}) {
  const pending = note.pending_action_id;
  return (
    <div
      data-testid="journal-note"
      data-note-id={note.id}
      data-state={note.state}
      className="flex flex-col gap-1 border-l-2 border-accent-gold-soft pl-3"
    >
      <Text as="p" variant="body">
        {note.label}
      </Text>
      {note.state === "done" ? (
        <div className="flex items-center gap-2">
          {note.assistant_action_id ? (
            <Button
              variant="text"
              size="sm"
              disabled={busy}
              aria-label={`Undo: ${note.label}`}
              onClick={() =>
                onAct({ kind: "undo", actionId: note.assistant_action_id! })
              }
            >
              Undo
            </Button>
          ) : null}
          <Text as="span" variant="dim" aria-hidden="true">
            ·
          </Text>
          <Button
            variant="text"
            size="sm"
            aria-label={`Discuss: ${note.label}`}
            onClick={() => onDiscuss(note)}
          >
            Discuss
          </Button>
        </div>
      ) : null}
      {note.state === "needs_ok" ? (
        <div className="flex flex-wrap items-center gap-2">
          <Text as="span" variant="micro">
            needs your OK
          </Text>
          {pending ? (
            <>
              <Button
                variant="gold-outline"
                size="sm"
                disabled={busy}
                onClick={() => onAct({ kind: "approve", pendingId: pending })}
              >
                Approve
              </Button>
              <Button
                variant="ghost"
                size="sm"
                disabled={busy}
                onClick={() => onAct({ kind: "reject", pendingId: pending })}
              >
                Reject
              </Button>
            </>
          ) : (
            note.choices.map((choice) => (
              <Button
                key={choice.id}
                variant="ghost"
                size="sm"
                disabled={busy}
                onClick={() =>
                  onAct({
                    kind: "choose",
                    noteId: note.id,
                    choiceId: choice.id,
                  })
                }
              >
                {choice.label}
              </Button>
            ))
          )}
        </div>
      ) : null}
      {note.state === "undone" ? (
        <Text as="p" variant="dim">
          Undone
        </Text>
      ) : null}
      {note.state === "declined" ? (
        <Text as="p" variant="dim">
          Left alone
        </Text>
      ) : null}
    </div>
  );
}

/**
 * The Journal margin: each thing Jarvis took from the entry, level with the
 * line that caused it. Done notes offer Undo · Discuss; needs-OK notes offer
 * their choices or Approve/Reject. Notes change only after a read and never
 * animate. When the window can't fit Conversation, entry and margin side by
 * side, the same notes fold into one line under the editor.
 */
export function JournalMargin({
  notes,
  text,
  lineTops,
  layout,
  busy,
  onAct,
  onDiscuss,
}: JournalMarginProps) {
  const [open, setOpen] = useState(false);
  const refs = useRef<(HTMLDivElement | null)[]>([]);
  const [tops, setTops] = useState<number[]>([]);
  const [height, setHeight] = useState(0);

  const placed = notes
    .map((note) => ({ note, line: noteLineIndex(text, note) }))
    .sort((a, b) => a.line - b.line);
  const key = placed.map((p) => p.note.id).join(",");

  useLayoutEffect(() => {
    if (layout !== "column") return;
    let floor = 0;
    let bottom = 0;
    const next = placed.map((p, i) => {
      const desired = lineTops?.[p.line] ?? 0;
      const top = Math.max(desired, floor);
      const noteBottom = top + (refs.current[i]?.offsetHeight ?? 0);
      floor = noteBottom + 8;
      bottom = Math.max(bottom, noteBottom);
      return top;
    });
    // Notes are absolute, so the column must grow to the last note or the
    // content below the entry sits underneath it.
    setHeight(bottom);
    setTops((prev) =>
      prev.length === next.length && prev.every((v, i) => v === next[i])
        ? prev
        : next,
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `key` stands for `placed`
  }, [layout, lineTops, key, notes, text]);

  if (notes.length === 0) return null;

  if (layout === "folded") {
    return (
      <section aria-label="Journal margin" className="mt-3 flex flex-col gap-3">
        <Button
          variant="text"
          size="sm"
          aria-expanded={open}
          className="self-start"
          onClick={() => setOpen((v) => !v)}
        >
          {notes.length} {notes.length === 1 ? "thing" : "things"} from this
          entry
        </Button>
        {open
          ? placed.map(({ note }) => (
              <NoteBody
                key={note.id}
                note={note}
                busy={busy}
                onAct={onAct}
                onDiscuss={onDiscuss}
              />
            ))
          : null}
      </section>
    );
  }

  return (
    <section
      aria-label="Journal margin"
      data-testid="journal-margin"
      className="relative w-56 shrink-0"
      style={{ minHeight: height }}
    >
      {placed.map(({ note }, i) => (
        <div
          key={note.id}
          ref={(el) => {
            refs.current[i] = el;
          }}
          className={cn("absolute inset-x-0")}
          style={{ top: tops[i] ?? 0 }}
        >
          <NoteBody
            note={note}
            busy={busy}
            onAct={onAct}
            onDiscuss={onDiscuss}
          />
        </div>
      ))}
    </section>
  );
}
