import type { ReactNode } from "react";
import { cn } from "./cn";

interface Props {
  children?: ReactNode;
  className?: string;
}

export function LoadingText({ children = "Loading…", className }: Props) {
  return (
    <p
      role="status"
      className={cn("text-body-sm italic text-text-dim", className)}
    >
      {children}
    </p>
  );
}
