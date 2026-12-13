import type { ComponentPropsWithRef } from "react";
import { cn } from "./cn";

/** A link that opens in a new tab: the `text` Button's look, on an anchor. */
export function ExternalLink({
  className,
  children,
  ref,
  ...rest
}: Omit<ComponentPropsWithRef<"a">, "target" | "rel">) {
  return (
    <a
      ref={ref}
      target="_blank"
      rel="noopener noreferrer"
      className={cn(
        "inline-flex items-center text-xs font-medium text-accent-umber hover:underline",
        className,
      )}
      {...rest}
    >
      {children}
    </a>
  );
}
