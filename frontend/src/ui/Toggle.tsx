import { cn } from "./cn";

interface Props {
  /** Current state of the switch. */
  checked: boolean;
  /** Called with the next state when the user activates the switch. */
  onChange: (next: boolean) => void;
  /** Accessible name — the visible label is rendered by the surrounding row. */
  label: string;
  disabled?: boolean;
  id?: string;
}

/**
 * A binary switch for settings. Renders as `role="switch"` so assistive tech
 * announces the on/off state; the visible label lives beside it in the row.
 */
export function Toggle({
  checked,
  onChange,
  label,
  disabled = false,
  id,
}: Props) {
  return (
    <button
      id={id}
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={cn(
        "group inline-flex h-11 min-w-11 shrink-0 cursor-pointer items-center justify-center",
        "disabled:cursor-not-allowed disabled:opacity-50",
      )}
    >
      <span
        aria-hidden="true"
        className={cn(
          "relative inline-flex h-6 w-11 items-center rounded-pill border transition-colors",
          "group-focus-visible:ring-2 group-focus-visible:ring-accent-umber",
          checked
            ? "border-text-primary bg-bg-button-primary"
            : "border-border-strong bg-bg-chip",
        )}
      >
        <span
          className={cn(
            "inline-block h-4 w-4 rounded-pill transition-transform",
            checked
              ? "translate-x-6 bg-text-oncard-dark"
              : "translate-x-1 bg-text-muted",
          )}
        />
      </span>
    </button>
  );
}
