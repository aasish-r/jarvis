import type { ButtonHTMLAttributes } from "react";
import { cn } from "./cn";

interface Props extends ButtonHTMLAttributes<HTMLButtonElement> {
  /** The note's number in the margin. */
  n: number;
  /** True while its note (or this marker) is hovered or focused. */
  active?: boolean;
}

/**
 * A small numbered marker that sits on a Journal entry line and points to the
 * margin note taken from it. 24px (the one control smaller than 44px: it rides
 * on a text line and the note beside it is the full-size target).
 */
export function NoteMarker({
  n,
  active,
  className,
  type = "button",
  ...rest
}: Props) {
  return (
    <button
      type={type}
      className={cn(
        "inline-flex size-6 shrink-0 items-center justify-center rounded-pill text-xs font-medium tabular-nums transition-colors",
        active
          ? "bg-bg-button-primary text-text-oncard-dark"
          : "bg-bg-chip text-text-muted hover:bg-bg-hover",
        className,
      )}
      {...rest}
    >
      {n}
    </button>
  );
}
