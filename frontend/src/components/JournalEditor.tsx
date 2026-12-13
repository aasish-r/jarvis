import { useCallback, useLayoutEffect, useRef, type RefObject } from "react";
import { isAskedLine } from "../lib/journalAskedLines";
import { cn } from "../ui";

const SHARED =
  "w-full min-h-[280px] font-serif text-prose whitespace-pre-wrap break-words";

/**
 * The entry editor. The text stays plain: a real textarea holds it, and a
 * mirror behind it draws the "Jarvis asked" lines (gold rule, italic). The
 * mirror also reports each line's top so the margin can sit level with its
 * source line.
 */
export function JournalEditor({
  text,
  onChange,
  textareaRef,
  onLineTops,
}: {
  text: string;
  onChange(value: string): void;
  textareaRef: RefObject<HTMLTextAreaElement | null>;
  /** Top (px, relative to the editor) of every line, in order. */
  onLineTops?(tops: number[]): void;
}) {
  const mirrorRef = useRef<HTMLDivElement>(null);
  const lines = text.split("\n");

  const measure = useCallback(() => {
    const mirror = mirrorRef.current;
    if (!mirror || !onLineTops) return;
    onLineTops(
      Array.from(mirror.children).map(
        (child) => (child as HTMLElement).offsetTop,
      ),
    );
  }, [onLineTops]);

  useLayoutEffect(() => {
    measure();
    window.addEventListener("resize", measure);
    return () => window.removeEventListener("resize", measure);
  }, [measure, text]);

  return (
    <div className="relative">
      <div
        ref={mirrorRef}
        aria-hidden="true"
        data-testid="journal-mirror"
        className={cn(
          SHARED,
          "pointer-events-none relative text-text-secondary",
        )}
      >
        {lines.map((line, index) => (
          <div
            key={index}
            data-asked={isAskedLine(line) || undefined}
            className={cn(
              "min-h-[1.5em]",
              isAskedLine(line) &&
                "-ml-3 border-l-2 border-accent-umber pl-2.5 italic text-text-muted",
            )}
          >
            {line || "\u200b"}
          </div>
        ))}
      </div>
      <textarea
        ref={textareaRef}
        value={text}
        onChange={(e) => onChange(e.target.value)}
        placeholder="Start writing…"
        className={cn(
          SHARED,
          "absolute inset-0 h-full resize-none overflow-hidden bg-transparent text-transparent caret-accent-umber placeholder:text-text-dim placeholder:italic focus:outline-none",
        )}
      />
    </div>
  );
}
