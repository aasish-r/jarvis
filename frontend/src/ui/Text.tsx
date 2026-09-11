import type { ComponentPropsWithoutRef, ElementType, ReactNode } from "react";
import { cn } from "./cn";

export type TextVariant =
  | "prose"
  | "quote"
  | "body"
  | "body-strong"
  | "label"
  | "muted"
  | "dim"
  | "micro";

const TEXT_VARIANTS: Record<TextVariant, string> = {
  prose: "font-serif text-prose text-text-secondary",
  quote: "font-serif text-label italic text-text-secondary",
  body: "text-body-sm text-text-primary",
  "body-strong": "text-sm text-text-primary",
  label: "text-label text-text-muted",
  muted: "text-xs text-text-muted",
  dim: "text-xs italic text-text-dim",
  micro: "text-micro font-medium uppercase tracking-label text-text-dim",
};

export type HeadingVariant = "display" | "hero" | "section" | "rail";

const HEADING_VARIANTS: Record<HeadingVariant, string> = {
  display: "font-serif text-display tracking-display text-text-primary",
  hero: "font-serif text-hero tracking-heading text-text-primary",
  section: "font-serif text-lg text-text-primary",
  rail: "text-sm font-medium tracking-tight text-text-primary",
};

type PolymorphicOwnProps<T extends ElementType, V> = {
  as?: T;
  variant?: V;
  className?: string;
  children?: ReactNode;
};

type PolymorphicProps<T extends ElementType, V> = PolymorphicOwnProps<T, V> &
  Omit<ComponentPropsWithoutRef<T>, keyof PolymorphicOwnProps<T, V>>;

export function Text<T extends ElementType = "span">({
  as,
  variant = "body",
  className,
  children,
  ...rest
}: PolymorphicProps<T, TextVariant>) {
  const Component = (as ?? "span") as ElementType;
  return (
    <Component className={cn(TEXT_VARIANTS[variant], className)} {...rest}>
      {children}
    </Component>
  );
}

export function Heading<T extends ElementType = "h2">({
  as,
  variant = "section",
  className,
  children,
  ...rest
}: PolymorphicProps<T, HeadingVariant>) {
  const Component = (as ?? "h2") as ElementType;
  return (
    <Component className={cn(HEADING_VARIANTS[variant], className)} {...rest}>
      {children}
    </Component>
  );
}

export function SectionLabel<T extends ElementType = "div">({
  as,
  className,
  children,
  ...rest
}: Omit<PolymorphicProps<T, never>, "variant">) {
  const Component = (as ?? "div") as ElementType;
  return (
    <Component className={cn(TEXT_VARIANTS.micro, className)} {...rest}>
      {children}
    </Component>
  );
}
