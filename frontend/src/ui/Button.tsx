import type { ComponentPropsWithRef, ReactNode } from "react";
import { cn } from "./cn";
import { Spinner } from "./Spinner";

export type ButtonVariant =
  | "primary"
  | "gold"
  | "gold-outline"
  | "ghost"
  | "danger"
  | "danger-text"
  | "text"
  | "on-dark"
  | "on-dark-danger";
export type ButtonSize = "sm" | "md" | "lg";

const VARIANTS: Record<ButtonVariant, string> = {
  primary:
    "bg-bg-button-primary text-text-oncard-dark hover:bg-bg-button-primary-hover active:bg-bg-button-primary-active",
  gold: "bg-accent-gold text-text-oncard-dark hover:bg-accent-gold-dark",
  "gold-outline":
    "border border-accent-gold bg-accent-gold-pale text-accent-gold-dark hover:bg-accent-gold-soft",
  ghost:
    "border border-border-default text-text-muted hover:bg-bg-chip hover:text-text-primary",
  danger: "bg-accent-red text-text-oncard-dark hover:bg-accent-red-dark",
  "danger-text": "px-0 py-0 text-accent-red hover:underline",
  text: "text-accent-gold hover:underline px-0 py-0",
  "on-dark":
    "text-text-oncard-dark hover:bg-bg-button-primary-hover active:bg-bg-button-primary-active",
  "on-dark-danger":
    "text-accent-gold-soft hover:bg-accent-red/20 hover:text-text-oncard-dark",
};

const SIZES: Record<ButtonSize, string> = {
  sm: "px-3 py-1.5 text-xs rounded-md",
  md: "px-4 py-2 text-sm rounded-md",
  lg: "px-4 py-2.5 text-sm rounded-md",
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
