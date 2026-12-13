import type { ButtonHTMLAttributes } from "react";
import { cn } from "./cn";

const SIZES = {
  sm: "h-11 w-11",
  md: "h-11 w-11",
} as const;

export type IconButtonSize = keyof typeof SIZES;

interface Props extends ButtonHTMLAttributes<HTMLButtonElement> {
  label: string;
  size?: IconButtonSize;
}

export function IconButton({
  label,
  size = "sm",
  className,
  children,
  type = "button",
  ...rest
}: Props) {
  return (
    <button
      type={type}
      aria-label={label}
      title={rest.title ?? label}
      className={cn(
        "inline-flex shrink-0 items-center justify-center rounded-lg text-text-secondary transition-colors hover:bg-bg-hover hover:text-text-primary disabled:cursor-not-allowed disabled:opacity-50",
        SIZES[size],
        className,
      )}
      {...rest}
    >
      {children}
    </button>
  );
}
