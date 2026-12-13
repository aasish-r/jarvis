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

/**
 * A colour override for a type variant. There is no tailwind-merge, so a
 * `className` colour cannot reliably beat the variant's own; `tone` replaces
 * the variant's colour instead of stacking a second one.
 */
export type TextTone =
  | "primary"
  | "secondary"
  | "muted"
  | "dim"
  | "danger"
  | "gold";

const TONES: Record<TextTone, string> = {
  primary: "text-text-primary",
  secondary: "text-text-secondary",
  muted: "text-text-muted",
  dim: "text-text-dim",
  danger: "text-accent-red",
  gold: "text-accent-umber",
};

/** Each variant is its type treatment plus its default colour. */
const TEXT_VARIANTS: Record<TextVariant, { type: string; tone: TextTone }> = {
  prose: { type: "text-prose", tone: "secondary" },
  quote: { type: "text-body-sm italic", tone: "secondary" },
  body: { type: "text-prose", tone: "primary" },
  "body-strong": { type: "text-prose font-medium", tone: "primary" },
  label: { type: "text-body-sm font-semibold", tone: "muted" },
  muted: { type: "text-body-sm", tone: "muted" },
  dim: { type: "text-xs", tone: "dim" },
  micro: { type: "text-xs", tone: "muted" },
};

export type HeadingVariant = "display" | "hero" | "section" | "rail";

const HEADING_VARIANTS: Record<HeadingVariant, string> = {
  display: "font-serif font-normal text-display tracking-display",
  hero: "text-hero font-semibold",
  section: "text-hero font-semibold",
  rail: "text-sm font-medium",
};

type PolymorphicOwnProps<T extends ElementType, V> = {
  as?: T;
  variant?: V;
  tone?: TextTone;
  className?: string;
  children?: ReactNode;
};

type PolymorphicProps<T extends ElementType, V> = PolymorphicOwnProps<T, V> &
  Omit<ComponentPropsWithoutRef<T>, keyof PolymorphicOwnProps<T, V>>;

export function Text<T extends ElementType = "span">({
  as,
  variant = "body",
  tone,
  className,
  children,
  ...rest
}: PolymorphicProps<T, TextVariant>) {
  const Component = (as ?? "span") as ElementType;
  const style = TEXT_VARIANTS[variant];
  return (
    <Component
      className={cn(style.type, TONES[tone ?? style.tone], className)}
      {...rest}
    >
      {children}
    </Component>
  );
}

export function Heading<T extends ElementType = "h2">({
  as,
  variant = "section",
  tone = "primary",
  className,
  children,
  ...rest
}: PolymorphicProps<T, HeadingVariant>) {
  const Component = (as ?? "h2") as ElementType;
  return (
    <Component
      className={cn(HEADING_VARIANTS[variant], TONES[tone], className)}
      {...rest}
    >
      {children}
    </Component>
  );
}

export function SectionLabel<T extends ElementType = "div">({
  as,
  className,
  children,
  ...rest
}: Omit<PolymorphicProps<T, never>, "variant" | "tone">) {
  const Component = (as ?? "div") as ElementType;
  return (
    <Component
      className={cn(TEXT_VARIANTS.label.type, TONES.muted, className)}
      {...rest}
    >
      {children}
    </Component>
  );
}
