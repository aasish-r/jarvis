import {
  useCallback,
  useImperativeHandle,
  useLayoutEffect,
  useRef,
  type ComponentPropsWithRef,
  type HTMLAttributes,
  type LabelHTMLAttributes,
  type ReactNode,
} from "react";
import { cn } from "./cn";

const FIELD_BASE =
  "w-full min-h-11 rounded-sm border border-border-strong bg-transparent text-text-primary outline-none transition-colors placeholder:text-text-dim focus:border-border-focus disabled:cursor-not-allowed disabled:opacity-50";

export function Label({
  className,
  ...rest
}: LabelHTMLAttributes<HTMLLabelElement>) {
  return (
    <label
      className={cn(
        "block text-body-sm font-semibold text-text-muted",
        className,
      )}
      {...rest}
    />
  );
}

interface InputProps extends ComponentPropsWithRef<"input"> {
  invalid?: boolean;
}

export function Input({ invalid, className, ...rest }: InputProps) {
  return (
    <input
      className={cn(
        FIELD_BASE,
        "px-3 py-2 text-prose",
        invalid && "border-accent-red",
        className,
      )}
      aria-invalid={invalid || undefined}
      {...rest}
    />
  );
}

interface TextareaProps extends ComponentPropsWithRef<"textarea"> {
  invalid?: boolean;
  /**
   * Grow with the text instead of scrolling inside a fixed box, up to 40% of
   * the viewport; past that it scrolls. `rows` sets the starting height.
   */
  grow?: boolean;
}

export function Textarea({
  invalid,
  grow,
  className,
  ref,
  value,
  ...rest
}: TextareaProps) {
  const innerRef = useRef<HTMLTextAreaElement>(null);
  useImperativeHandle(ref, () => innerRef.current as HTMLTextAreaElement, []);

  const fit = useCallback(() => {
    const el = innerRef.current;
    if (!grow || !el) return;
    el.style.height = "auto";
    const border = el.offsetHeight - el.clientHeight;
    const full = el.scrollHeight + border;
    el.style.height = `${full}px`;
    // Scroll only once the cap is reached; below it a scrollbar would flicker.
    el.style.overflowY = el.offsetHeight < full ? "auto" : "hidden";
  }, [grow]);

  // Re-fit on every value change, including a programmatic clear after send.
  useLayoutEffect(fit, [fit, value]);

  // A narrower box wraps more lines: re-fit when the width changes.
  useLayoutEffect(() => {
    const el = innerRef.current;
    if (!grow || !el || typeof ResizeObserver === "undefined") return;
    let width = el.clientWidth;
    const observer = new ResizeObserver(() => {
      if (el.clientWidth === width) return;
      width = el.clientWidth;
      fit();
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, [grow, fit]);

  return (
    <textarea
      ref={innerRef}
      value={value}
      className={cn(
        FIELD_BASE,
        "resize-none px-3 py-2 text-prose",
        grow && "max-h-[40vh]",
        invalid && "border-accent-red",
        className,
      )}
      aria-invalid={invalid || undefined}
      {...rest}
      onInput={(e) => {
        rest.onInput?.(e);
        fit();
      }}
    />
  );
}

interface SelectProps extends ComponentPropsWithRef<"select"> {
  invalid?: boolean;
}

export function Select({ invalid, className, ...rest }: SelectProps) {
  return (
    <select
      className={cn(
        FIELD_BASE,
        "px-3 py-2 text-prose",
        invalid && "border-accent-red",
        className,
      )}
      aria-invalid={invalid || undefined}
      {...rest}
    />
  );
}

export function InlineInput({
  className,
  ...rest
}: ComponentPropsWithRef<"input">) {
  return (
    <input
      className={cn(
        "rounded-sm border border-dashed border-border-focus bg-bg-edit px-2 py-1 text-prose text-text-primary outline-none",
        className,
      )}
      {...rest}
    />
  );
}

export function FieldHint({
  className,
  ...rest
}: HTMLAttributes<HTMLParagraphElement>) {
  return (
    <p
      className={cn("mt-1 text-body-sm text-text-muted", className)}
      {...rest}
    />
  );
}

interface FieldProps {
  label?: ReactNode;
  hint?: ReactNode;
  error?: ReactNode;
  htmlFor?: string;
  className?: string;
  children: ReactNode;
}

export function Field({
  label,
  hint,
  error,
  htmlFor,
  className,
  children,
}: FieldProps) {
  return (
    <div className={className}>
      {label ? <Label htmlFor={htmlFor}>{label}</Label> : null}
      <div className="mt-1">{children}</div>
      {error ? (
        <p role="alert" className="mt-1 text-body-sm text-accent-red">
          {error}
        </p>
      ) : hint ? (
        <FieldHint>{hint}</FieldHint>
      ) : null}
    </div>
  );
}
