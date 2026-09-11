import type { ComponentPropsWithoutRef, ElementType, ReactNode } from "react";
import { cn } from "./cn";

export type CardVariant = "default" | "subtle" | "high" | "ai";
export type CardPadding = "none" | "sm" | "md" | "lg";

const VARIANTS: Record<CardVariant, string> = {
  default: "border-border-default",
  subtle: "border-border-subtle",
  high: "border-border-default border-l-[3px] border-l-accent-red",
  ai: "border-border-default border-l-[3px] border-l-accent-gold bg-bg-edit",
};

const PADDINGS: Record<CardPadding, string> = {
  none: "",
  sm: "p-3",
  md: "p-4",
  lg: "p-5",
};

type CardOwnProps<T extends ElementType> = {
  as?: T;
  variant?: CardVariant;
  padding?: CardPadding;
  className?: string;
  children?: ReactNode;
};

type CardProps<T extends ElementType> = CardOwnProps<T> &
  Omit<ComponentPropsWithoutRef<T>, keyof CardOwnProps<T>>;

export function Card<T extends ElementType = "div">({
  as,
  variant = "default",
  padding = "md",
  className,
  children,
  ...rest
}: CardProps<T>) {
  const Component = (as ?? "div") as ElementType;
  return (
    <Component
      className={cn(
        "bg-bg-card border rounded-lg",
        VARIANTS[variant],
        PADDINGS[padding],
        className,
      )}
      {...rest}
    >
      {children}
    </Component>
  );
}
