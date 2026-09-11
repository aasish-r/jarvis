import type { HTMLAttributes } from "react";
import { cn } from "./cn";

interface Props extends HTMLAttributes<HTMLHRElement> {
  variant?: "subtle" | "default";
}

export function Divider({ variant = "subtle", className, ...rest }: Props) {
  return (
    <hr
      className={cn(
        "border-0 border-t",
        variant === "subtle" ? "border-border-subtle" : "border-border-default",
        className,
      )}
      {...rest}
    />
  );
}
