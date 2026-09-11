import type { ReactNode } from "react";
import { cn } from "./cn";

interface Props {
  children?: ReactNode;
  className?: string;
}

export function EmptyState({ children = "—", className }: Props) {
  return (
    <p className={cn("text-body-sm italic text-text-dim", className)}>
      {children}
    </p>
  );
}
