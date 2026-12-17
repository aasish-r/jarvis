import { type ComponentPropsWithRef, useId } from "react";
import "./ui.css";

export interface FieldProps extends Omit<ComponentPropsWithRef<"input">, "id"> {
  label: string;
  hint?: string;
}

/** A labelled input. The label is always visible: placeholders vanish when you type. */
export function Field({ label, hint, className, ...rest }: FieldProps) {
  const id = useId();
  const hintId = hint ? `${id}-hint` : undefined;
  return (
    <div className={["j-field", className].filter(Boolean).join(" ")}>
      <label className="j-field__label" htmlFor={id}>
        {label}
      </label>
      <input id={id} className="j-field__input" aria-describedby={hintId} {...rest} />
      {hint && (
        <p className="j-field__hint" id={hintId}>
          {hint}
        </p>
      )}
    </div>
  );
}
