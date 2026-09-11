import type {
  HTMLAttributes,
  InputHTMLAttributes,
  LabelHTMLAttributes,
  ReactNode,
  SelectHTMLAttributes,
  TextareaHTMLAttributes,
} from "react";
import { cn } from "./cn";

const FIELD_BASE =
  "w-full rounded-md border border-border-default bg-bg-page text-text-primary outline-none transition-colors placeholder:text-text-dim focus:border-border-focus disabled:cursor-not-allowed disabled:opacity-50";

export function Label({
  className,
  ...rest
}: LabelHTMLAttributes<HTMLLabelElement>) {
  return (
    <label
      className={cn("block text-label font-medium text-text-muted", className)}
      {...rest}
    />
  );
}

interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  invalid?: boolean;
}

export function Input({ invalid, className, ...rest }: InputProps) {
  return (
    <input
      className={cn(
        FIELD_BASE,
        "px-3 py-2 text-body-sm",
        invalid && "border-accent-red",
        className,
      )}
      aria-invalid={invalid || undefined}
      {...rest}
    />
  );
}

interface TextareaProps extends TextareaHTMLAttributes<HTMLTextAreaElement> {
  invalid?: boolean;
}

export function Textarea({ invalid, className, ...rest }: TextareaProps) {
  return (
    <textarea
      className={cn(
        FIELD_BASE,
        "resize-none px-3 py-2 text-body-sm",
        invalid && "border-accent-red",
        className,
      )}
      aria-invalid={invalid || undefined}
      {...rest}
    />
  );
}

interface SelectProps extends SelectHTMLAttributes<HTMLSelectElement> {
  invalid?: boolean;
}

export function Select({ invalid, className, ...rest }: SelectProps) {
  return (
    <select
      className={cn(
        FIELD_BASE,
        "px-3 py-2 text-body-sm",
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
}: InputHTMLAttributes<HTMLInputElement>) {
  return (
    <input
      className={cn(
        "rounded-sm border border-dashed border-border-focus bg-bg-edit px-2 py-1 text-body-sm text-text-primary outline-none",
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
      className={cn("mt-1 text-label italic text-text-dim", className)}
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
        <p role="alert" className="mt-1 text-label text-accent-red">
          {error}
        </p>
      ) : hint ? (
        <FieldHint>{hint}</FieldHint>
      ) : null}
    </div>
  );
}
