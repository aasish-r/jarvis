import type { ReactNode } from "react";
import { cn } from "./cn";

export type BannerTone = "info" | "danger";

interface Props {
  tone?: BannerTone;
  variant?: "default" | "inline";
  icon?: ReactNode;
  children: ReactNode;
  className?: string;
}

export function Banner({
  tone = "info",
  variant = "default",
  icon,
  children,
  className,
}: Props) {
  const role = tone === "danger" ? "alert" : "status";
  return (
    <div
      role={role}
      className={cn(
        "flex items-start gap-3 rounded-md text-body-sm",
        variant === "default" &&
          "border border-border-default border-l-4 bg-bg-card px-4 py-3",
        variant === "default" &&
          (tone === "danger" ? "border-l-accent-red" : "border-l-accent-gold"),
        variant === "inline" &&
          "border border-border-subtle bg-accent-gold-pale/20 px-3 py-2",
        className,
      )}
    >
      {icon ? <span className="mt-0.5 shrink-0">{icon}</span> : null}
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  );
}
