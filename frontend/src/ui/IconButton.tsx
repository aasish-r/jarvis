import type { ButtonHTMLAttributes } from "react";
import { cn } from "./cn";

const SIZES = {
  sm: "h-6 w-6",
  md: "h-8 w-8",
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
        "inline-flex shrink-0 items-center justify-center rounded-md text-text-dim transition-colors hover:bg-bg-chip hover:text-text-primary disabled:cursor-not-allowed disabled:opacity-50",
        SIZES[size],
        className,
      )}
      {...rest}
    >
      {children}
    </button>
  );
}
