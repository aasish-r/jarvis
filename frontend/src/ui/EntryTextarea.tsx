import type { ComponentPropsWithRef } from "react";
import { cn } from "./cn";

/**
 * The Journal entry's text box: Fraunces, no border, transparent text over a
 * mirror that draws the lines (see `JournalEditor`). It shares `ENTRY_TEXT`
 * with the mirror so both wrap identically.
 */
export const ENTRY_TEXT =
  "w-full min-h-[280px] font-serif text-prose whitespace-pre-wrap break-words pr-10";

export function EntryTextarea({
  className,
  ...rest
}: ComponentPropsWithRef<"textarea">) {
  return (
    <textarea
      className={cn(
        ENTRY_TEXT,
        "absolute inset-0 h-full resize-none overflow-hidden bg-transparent text-transparent caret-accent-umber placeholder:text-text-dim placeholder:italic focus:outline-none",
        className,
      )}
      {...rest}
    />
  );
}
