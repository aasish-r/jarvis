import type { ComponentPropsWithRef } from "react";
import { cn } from "./cn";
import { SHELL_ICON_CLASS } from "./shellControl";

interface Props extends ComponentPropsWithRef<"button"> {
  /** Accessible name (also the tooltip unless `title` is given). */
  label: string;
}

/** An icon-only button with a 44px hit area, for the top bar and the rail. */
export function ShellIconButton({
  label,
  className,
  children,
  type = "button",
  ...rest
}: Props) {
  return (
    <button
      type={type}
      aria-label={label}
      title={rest.title ?? label}
      className={cn(SHELL_ICON_CLASS, className)}
      {...rest}
    >
      {children}
    </button>
  );
}
