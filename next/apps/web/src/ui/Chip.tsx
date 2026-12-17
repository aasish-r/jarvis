import type { ComponentPropsWithRef } from "react";
import "./ui.css";

export interface ChipProps extends ComponentPropsWithRef<"button"> {
  /** Set for a toggle; leave out for a small action. */
  pressed?: boolean;
  /** Dates and day letters. */
  mono?: boolean;
}

export function Chip({ pressed, mono, className, type = "button", ...rest }: ChipProps) {
  const cls = ["j-chip", mono && "j-chip--mono", className].filter(Boolean).join(" ");
  return <button type={type} className={cls} aria-pressed={pressed} {...rest} />;
}
