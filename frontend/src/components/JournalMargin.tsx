import { useState } from "react";
import type { PlacedNote } from "../lib/journalNotes";
import type { NoteAction } from "../hooks/useJournal";
import { Button, Chip, Text, cn } from "../ui";

export interface JournalMarginProps {
  /** The notes in entry order, numbered. */
  placed: PlacedNote[];
  /** `column` sits beside the entry; `folded` is one line under the editor. */
  layout: "column" | "folded";
  busy?: boolean;
  /** The note being hovered or focused (here or by its line marker). */
  activeNoteId?: string | null;
  onActive?(noteId: string | null): void;
  onAct(action: NoteAction): void;
  onDiscuss(placed: PlacedNote): void;
}

function NoteBody({
  placed,
  busy,
  active,
  onActive,
  onAct,
  onDiscuss,
}: {
  placed: PlacedNote;
  busy?: boolean;
  active: boolean;
  onActive?(noteId: string | null): void;
  onAct(action: NoteAction): void;
  onDiscuss(placed: PlacedNote): void;
}) {
  const { note, n } = placed;
  const pending = note.pending_action_id;
  return (
    <li
      data-testid="journal-note"
      data-note-id={note.id}
      data-state={note.state}
      data-active={active || undefined}
      onMouseEnter={() => onActive?.(note.id)}
      onMouseLeave={() => onActive?.(null)}
      onFocus={() => onActive?.(note.id)}
      onBlur={() => onActive?.(null)}
      className={cn(
        "flex gap-2 border-t border-border-subtle py-2 first:border-t-0",
        active && "bg-bg-hover",
      )}
    >
      <Chip micro size="sm" className="mt-1 h-fit" aria-label={`Note ${n}`}>
        {n}
      </Chip>
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <Text as="p" variant="body">
          {note.label}
        </Text>
        {note.state === "needs_ok" ? (
          <Text as="span" variant="micro">
            Needs your OK
          </Text>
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
        <div className="flex flex-wrap items-center">
          {note.state === "done" && note.assistant_action_id ? (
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
          {note.state === "needs_ok" && pending ? (
            <>
              <Button
                variant="ghost"
                size="sm"
                disabled={busy}
                onClick={() => onAct({ kind: "approve", pendingId: pending })}
              >
                Approve
              </Button>
              <Button
                variant="quiet"
                size="sm"
                disabled={busy}
                onClick={() => onAct({ kind: "reject", pendingId: pending })}
              >
                Reject
              </Button>
            </>
          ) : null}
          {note.state === "needs_ok" && !pending
            ? note.choices.map((choice) => (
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
            : null}
          <Button
            variant="text"
            size="sm"
            aria-label={`Discuss: ${note.label}`}
            onClick={() => onDiscuss(placed)}
          >
            Discuss
          </Button>
        </div>
      </div>
    </li>
  );
}

/**
 * The Journal margin: every note Jarvis took from the entry, packed one under
 * another and numbered, each with a numbered marker on its source line.
 * Hovering or focusing a note lights its line, and a line's marker lights its
 * note. Every note, in any state, can be talked over (Discuss puts a reference
 * in the Conversation's composer). Notes change only after a read and never
 * animate. When the window can't fit Conversation, entry and margin side by
 * side, the same notes fold into one line under the editor.
 */
export function JournalMargin({
  placed,
  layout,
  busy,
  activeNoteId = null,
  onActive,
  onAct,
  onDiscuss,
}: JournalMarginProps) {
  const [open, setOpen] = useState(false);
  if (placed.length === 0) return null;

  const needOk = placed.filter((p) => p.note.state === "needs_ok").length;
  const list = (
    <ol className="flex flex-col">
      {placed.map((p) => (
        <NoteBody
          key={p.note.id}
          placed={p}
          busy={busy}
          active={activeNoteId === p.note.id}
          onActive={onActive}
          onAct={onAct}
          onDiscuss={onDiscuss}
        />
      ))}
    </ol>
  );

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
          {placed.length} {placed.length === 1 ? "thing" : "things"} from this
          entry{needOk > 0 ? ` · ${needOk} need your OK` : ""}
        </Button>
        {open ? list : null}
      </section>
    );
  }

  return (
    <section
      aria-label="Journal margin"
      data-testid="journal-margin"
      className="w-64 shrink-0"
    >
      <Text as="p" variant="label" className="mb-1">
        {placed.length} {placed.length === 1 ? "thing" : "things"} from this
        entry{needOk > 0 ? ` · ${needOk} need your OK` : ""}
      </Text>
      {list}
    </section>
  );
}
