import type { ButtonHTMLAttributes, ReactNode } from "react";
import { cn } from "./cn";

export type OptionRowVariant = "boxed" | "flush";

interface Props extends ButtonHTMLAttributes<HTMLButtonElement> {
  selected?: boolean;
  /** `boxed` (default) is a bordered picker row; `flush` is a borderless list row. */
  variant?: OptionRowVariant;
  children: ReactNode;
}

/**
 * A full-width selectable row, used for pickers where one option in a list is
 * chosen (a reason, a review step) and, `flush`, for tappable list rows (a
 * ledger row, a spending bar). Styled as a row, not a button: the label is the
 * content and the selection is the affordance.
 *
 * Radios semantics are the caller's job (`role="radio"` + `aria-checked`) so
 * the row can also be used for a single toggle.
 */
export function OptionRow({
  selected = false,
  variant = "boxed",
  className,
  children,
  type = "button",
  ...rest
}: Props) {
  return (
    <button
      type={type}
      className={cn(
        "flex w-full flex-col items-start gap-0.5 min-h-14 rounded-lg text-left transition-colors disabled:cursor-not-allowed disabled:opacity-50",
        variant === "boxed" && "border px-3 py-2",
        variant === "flush" && "px-3 py-1.5",
        variant === "boxed" &&
          (selected
            ? "border-accent-umber bg-bg-hover"
            : "border-border-default hover:bg-bg-hover"),
        variant === "flush" && (selected ? "bg-bg-hover" : "hover:bg-bg-hover"),
        className,
      )}
      {...rest}
    >
      {children}
    </button>
  );
}
