import type { ComponentPropsWithRef, ReactNode } from "react";
import { cn } from "./cn";
import { Spinner } from "./Spinner";

export type ButtonVariant =
  | "primary"
  | "secondary"
  | "gold"
  | "gold-outline"
  | "ghost"
  | "quiet"
  | "danger"
  | "danger-text"
  | "text"
  | "on-dark"
  | "on-dark-danger";
export type ButtonSize = "sm" | "md" | "lg";

/**
 * Look A: primary is ink on ground, secondary a 1px muted border, ghost and
 * text are umber words, quiet is secondary-ink words (the name menu), danger is red text only. `gold` and `gold-outline`
 * are kept so callers compile; they render as primary and an umber outline.
 */
const VARIANTS: Record<ButtonVariant, string> = {
  primary:
    "bg-bg-button-primary text-text-oncard-dark hover:bg-bg-button-primary-hover active:bg-bg-button-primary-active",
  secondary:
    "border border-border-strong bg-transparent text-text-primary hover:bg-bg-hover",
  gold: "bg-bg-button-primary text-text-oncard-dark hover:bg-bg-button-primary-hover active:bg-bg-button-primary-active",
  "gold-outline":
    "border border-accent-umber bg-transparent text-accent-umber hover:bg-bg-hover",
  ghost: "text-accent-umber hover:bg-bg-hover hover:text-accent-umber-hover",
  quiet: "text-text-secondary hover:bg-bg-hover hover:text-text-primary",
  danger: "text-accent-red hover:bg-bg-hover",
  "danger-text": "text-accent-red hover:underline",
  text: "text-accent-umber hover:text-accent-umber-hover hover:underline",
  "on-dark":
    "text-text-oncard-dark hover:bg-bg-button-primary-hover active:bg-bg-button-primary-active",
  "on-dark-danger":
    "text-accent-gold-soft hover:bg-bg-button-primary-hover hover:text-text-oncard-dark",
};

const SIZES: Record<ButtonSize, string> = {
  sm: "min-h-11 px-3 text-sm rounded-lg",
  md: "min-h-11 px-4 text-sm rounded-lg",
  lg: "min-h-11 px-5 text-sm rounded-lg",
};

interface Props extends ComponentPropsWithRef<"button"> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  loading?: boolean;
  fullWidth?: boolean;
  leftIcon?: ReactNode;
  rightIcon?: ReactNode;
}

export function Button({
  variant = "primary",
  size = "md",
  loading = false,
  fullWidth = false,
  leftIcon,
  rightIcon,
  disabled,
  className,
  children,
  type = "button",
  ref,
  ...rest
}: Props) {
  return (
    <button
      ref={ref}
      type={type}
      className={cn(
        "inline-flex items-center justify-center gap-2 font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50",
        VARIANTS[variant],
        SIZES[size],
        fullWidth && "w-full",
        className,
      )}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      {...rest}
    >
      {loading ? <Spinner size="sm" /> : leftIcon}
      {children}
      {!loading && rightIcon}
    </button>
  );
}
