import { cn } from "./cn";

interface Props {
  value: number;
  className?: string;
  label?: string;
}

export function ProgressBar({ value, className, label }: Props) {
  const pct = Math.max(0, Math.min(100, value));
  return (
    <div
      role="progressbar"
      aria-valuenow={pct}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-label={label}
      className={cn(
        "h-[3px] w-full overflow-hidden rounded-sm bg-accent-gold-pale",
        className,
      )}
    >
      <div
        className="h-full rounded-sm bg-accent-gold transition-[width] duration-300 ease-out"
        style={{ width: `${pct}%` }}
      />
    </div>
  );
}
