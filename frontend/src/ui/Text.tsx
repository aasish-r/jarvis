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
  gold: "text-accent-gold-dark",
};

/** Each variant is its type treatment plus its default colour. */
const TEXT_VARIANTS: Record<TextVariant, { type: string; tone: TextTone }> = {
  prose: { type: "font-serif text-prose", tone: "secondary" },
  quote: { type: "font-serif text-label italic", tone: "secondary" },
  body: { type: "text-body-sm", tone: "primary" },
  "body-strong": { type: "text-sm", tone: "primary" },
  label: { type: "text-label", tone: "muted" },
  muted: { type: "text-xs", tone: "muted" },
  dim: { type: "text-xs italic", tone: "dim" },
  micro: {
    type: "text-micro font-medium uppercase tracking-label",
    tone: "dim",
  },
};

export type HeadingVariant = "display" | "hero" | "section" | "rail";

const HEADING_VARIANTS: Record<HeadingVariant, string> = {
  display: "font-serif text-display tracking-display",
  hero: "font-serif text-hero tracking-heading",
  section: "font-serif text-lg",
  rail: "text-sm font-medium tracking-tight",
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
      className={cn(TEXT_VARIANTS.micro.type, TONES.dim, className)}
      {...rest}
    >
      {children}
    </Component>
  );
}
