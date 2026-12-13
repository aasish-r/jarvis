import type { ButtonHTMLAttributes } from "react";
import { cn } from "./cn";

interface RowButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  /**
   * Stretch the hit area over the nearest `relative` ancestor (the card), so the
   * whole card opens and the focus ring can be drawn around the card, not just
   * around the text. Other controls in the card sit above it.
   */
  stretch?: boolean;
}

/**
 * A left-aligned, full-width button for opening a row or card from its title.
 * It carries no chrome of its own: the row decides how focus shows.
 */
export function RowButton({
  stretch = false,
  className,
  type = "button",
  ...rest
}: RowButtonProps) {
  return (
    <button
      type={type}
      data-row-open=""
      className={cn(
        "block w-full min-w-0 text-left outline-none",
        stretch && "after:absolute after:inset-0",
        className,
      )}
      {...rest}
    />
  );
}

interface ChipButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  /** The chip is selected (a filter that is on). */
  active?: boolean;
}

/**
 * A chip that is a toggle (a tag filter). It looks like `Chip` but keeps a 44px
 * hit area without making the chip itself tall.
 */
export function ChipButton({
  active = false,
  className,
  type = "button",
  ...rest
}: ChipButtonProps) {
  return (
    <button
      type={type}
      aria-pressed={active}
      className={cn(
        "relative inline-flex items-center gap-1 whitespace-nowrap rounded-pill px-3 py-1 text-xs font-medium transition-colors before:absolute before:inset-x-0 before:-inset-y-2 before:content-['']",
        active
          ? "bg-accent-gold-pale text-accent-umber"
          : "bg-bg-chip text-text-muted hover:text-text-primary",
        className,
      )}
      {...rest}
    />
  );
}
