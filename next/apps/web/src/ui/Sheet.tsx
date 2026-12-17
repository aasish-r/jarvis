import type { HTMLAttributes, ReactNode } from "react";
import "./ui.css";

export interface SheetProps extends Omit<HTMLAttributes<HTMLElement>, "title"> {
  title?: ReactNode;
  /** Buttons at the foot of the sheet. */
  actions?: ReactNode;
  /** Announce changes to screen readers: the sheet speaks when the weeks change under a held block. */
  live?: boolean;
}

export function Sheet({ title, actions, live, children, className, ...rest }: SheetProps) {
  return (
    <section
      className={["j-sheet", className].filter(Boolean).join(" ")}
      aria-live={live ? "polite" : undefined}
      {...rest}
    >
      {title != null && <h2 className="j-sheet__title">{title}</h2>}
      {children}
      {actions != null && <div className="j-sheet__actions">{actions}</div>}
    </section>
  );
}
