import type { HTMLAttributes } from "react";
import { cn } from "./cn";

interface Props extends HTMLAttributes<HTMLHRElement> {
  /** Kept for callers; both render the one hairline. */
  variant?: "subtle" | "default";
}

export function Divider({ variant = "subtle", className, ...rest }: Props) {
  return (
    <hr
      className={cn("border-0 border-t", "border-border-default", className)}
      data-variant={variant}
      {...rest}
    />
  );
}
