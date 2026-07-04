import { useState, type ReactNode } from "react";

interface Props {
  label: string;
  labelColor: string;
  count: number;
  totalMinutes: number;
  defaultOpen: boolean;
  children: ReactNode;
}

export function UrgencySection({
  label,
  labelColor,
  count,
  totalMinutes,
  defaultOpen,
  children,
}: Props) {
  const [open, setOpen] = useState(defaultOpen);

  const hours = Math.floor(totalMinutes / 60);
  const mins = Math.round(totalMinutes % 60);
  const timeLabel =
    hours > 0 && mins > 0
      ? `${hours}h ${mins}m`
      : hours > 0
        ? `${hours}h`
        : `${mins}m`;

  return (
    <div>
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        className="w-full flex items-center gap-1.5 px-3 py-1.5"
      >
        <span
          className="text-[11px] text-text-dim transition-transform duration-150 inline-block"
          style={{ transform: open ? "rotate(90deg)" : "rotate(0deg)" }}
        >
          &#9656;
        </span>
        <span
          className={`text-[9px] uppercase tracking-wider font-semibold ${labelColor}`}
        >
          {label}
        </span>
        <span className="text-[9px] text-text-dim ml-auto">{timeLabel}</span>
        <span className="text-[9px] bg-bg-chip rounded-full px-1.5 text-text-dim">
          {count}
        </span>
      </button>
      {open && <div className="space-y-1.5 px-3 pb-2">{children}</div>}
    </div>
  );
}
