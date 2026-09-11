import type { HTMLAttributes, ReactNode } from "react";
import { cn } from "./cn";

export type ChipVariant = "neutral" | "gold" | "danger" | "outline" | "plain";
export type ChipShape = "pill" | "rail";
export type ChipSize = "sm" | "md";

const VARIANTS: Record<ChipVariant, string> = {
  neutral: "bg-bg-chip text-text-muted",
  gold: "bg-accent-gold-pale text-accent-gold",
  danger: "bg-danger-bg text-accent-red",
  outline: "border border-border-default bg-bg-card text-text-muted",
  plain: "",
};

const SHAPES: Record<ChipShape, string> = {
  pill: "rounded-pill",
  rail: "rounded-lg",
};

const SIZES: Record<ChipSize, string> = {
  sm: "px-1.5 py-0.5",
  md: "px-2 py-0.5",
};

interface Props extends HTMLAttributes<HTMLSpanElement> {
  variant?: ChipVariant;
  shape?: ChipShape;
  size?: ChipSize;
  micro?: boolean;
  children: ReactNode;
}

export function Chip({
  variant = "neutral",
  shape = "pill",
  size = "md",
  micro = false,
  className,
  children,
  ...rest
}: Props) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 whitespace-nowrap",
        micro && "text-micro font-medium uppercase tracking-label",
        !micro && "text-tiny",
        SHAPES[shape],
        SIZES[size],
        VARIANTS[variant],
        className,
      )}
      {...rest}
    >
      {children}
    </span>
  );
}
