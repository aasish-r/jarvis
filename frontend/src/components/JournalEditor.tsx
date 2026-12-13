import {
  useCallback,
  useLayoutEffect,
  useRef,
  useState,
  type RefObject,
} from "react";
import { isAskedLine } from "../lib/journalAskedLines";
import type { PlacedNote } from "../lib/journalNotes";
import { ENTRY_TEXT, EntryTextarea, NoteMarker, cn } from "../ui";

/**
 * The entry editor. The text stays plain: a real textarea holds it, and a
 * mirror behind it draws the "Jarvis asked" lines (umber rule, italic) and the
 * highlight of the line a hovered or focused note came from. A numbered marker
 * on each source line points to its note in the margin.
 */
export function JournalEditor({
  text,
  onChange,
  textareaRef,
  placed = [],
  activeNoteId = null,
  onActive,
}: {
  text: string;
  onChange(value: string): void;
  textareaRef: RefObject<HTMLTextAreaElement | null>;
  /** The numbered notes, to mark their source lines. */
  placed?: PlacedNote[];
  /** The note being hovered or focused (in the margin or by its marker). */
  activeNoteId?: string | null;
  onActive?(noteId: string | null): void;
}) {
  const mirrorRef = useRef<HTMLDivElement>(null);
  const [lineTops, setLineTops] = useState<number[]>([]);
  const lines = text.split("\n");
  const activeLine =
    placed.find((p) => p.note.id === activeNoteId)?.line ?? null;

  const measure = useCallback(() => {
    const mirror = mirrorRef.current;
    if (!mirror) return;
    const next = Array.from(mirror.children).map(
      (child) => (child as HTMLElement).offsetTop,
    );
    setLineTops((prev) =>
      prev.length === next.length && prev.every((v, i) => v === next[i])
        ? prev
        : next,
    );
  }, []);

  useLayoutEffect(() => {
    measure();
    window.addEventListener("resize", measure);
    return () => window.removeEventListener("resize", measure);
  }, [measure, text]);

  const byLine = new Map<number, PlacedNote[]>();
  for (const p of placed)
    byLine.set(p.line, [...(byLine.get(p.line) ?? []), p]);

  return (
    <div className="relative">
      <div
        ref={mirrorRef}
        aria-hidden="true"
        data-testid="journal-mirror"
        className={cn(
          ENTRY_TEXT,
          "pointer-events-none relative text-text-secondary",
        )}
      >
        {lines.map((line, index) => (
          <div
            key={index}
            data-asked={isAskedLine(line) || undefined}
            data-highlight={activeLine === index || undefined}
            className={cn(
              "min-h-[1.5em] rounded-sm",
              activeLine === index && "bg-bg-hover",
              isAskedLine(line) &&
                "-ml-3 border-l-2 border-accent-umber pl-2.5 italic text-text-muted",
            )}
          >
            {line || "​"}
          </div>
        ))}
      </div>
      <EntryTextarea
        ref={textareaRef}
        value={text}
        onChange={(e) => onChange(e.target.value)}
        placeholder="Start writing…"
        aria-label="Journal entry"
      />
      {[...byLine.entries()].map(([line, group]) => (
        <div
          key={line}
          className="absolute right-0 flex gap-1"
          style={{ top: (lineTops[line] ?? 0) + 1 }}
        >
          {group.map((p) => (
            <NoteMarker
              key={p.note.id}
              n={p.n}
              active={activeNoteId === p.note.id}
              aria-label={`Note ${p.n}: ${p.note.label}`}
              data-testid={`journal-marker-${p.n}`}
              onMouseEnter={() => onActive?.(p.note.id)}
              onMouseLeave={() => onActive?.(null)}
              onFocus={() => onActive?.(p.note.id)}
              onBlur={() => onActive?.(null)}
            />
          ))}
        </div>
      ))}
    </div>
  );
}
