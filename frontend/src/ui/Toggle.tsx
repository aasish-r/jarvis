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
        "relative inline-flex h-5 w-9 shrink-0 cursor-pointer items-center rounded-pill border transition-colors",
        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-gold",
        "disabled:cursor-not-allowed disabled:opacity-50",
        checked
          ? "border-accent-gold bg-accent-gold"
          : "border-border-default bg-bg-chip",
      )}
    >
      <span
        aria-hidden="true"
        className={cn(
          "inline-block h-3.5 w-3.5 rounded-pill bg-bg-card transition-transform",
          checked ? "translate-x-4" : "translate-x-1",
        )}
      />
    </button>
  );
}
