// 7-chip day-of-week picker (D-13).
//
// `lg` (32px) variant — interactive modal control with shortcut row above.
// `sm` (16px) variant — read-only display on cards (UI-SPEC §dow chips).
//
// Mask is a 7-char string in MTWTFSS order; active days are the day letter,
// inactive days are `-`. Examples: `MTWTFSS` (every day), `MTWTF--` (weekdays),
// `-----SS` (weekends).

const DOW_INDEX = ["M", "T", "W", "T", "F", "S", "S"] as const;

const SHORTCUTS: { label: string; mask: string }[] = [
  { label: "Every day", mask: "MTWTFSS" },
  { label: "Weekdays", mask: "MTWTF--" },
  { label: "Weekends", mask: "-----SS" },
];

interface Props {
  mask: string;
  onChange: (mask: string) => void;
  size?: "sm" | "lg";
}

function toggleAt(mask: string, idx: number): string {
  const chars = mask.split("");
  chars[idx] = chars[idx] === "-" ? DOW_INDEX[idx] : "-";
  return chars.join("");
}

export function DowChipPicker({ mask, onChange, size = "lg" }: Props) {
  const safeMask = mask.length === 7 ? mask : "-------";

  if (size === "sm") {
    // Read-only display variant (16px chips, no shortcut row, no interactivity)
    return (
      <div
        className="inline-flex gap-0.5 pointer-events-none"
        aria-hidden="true"
      >
        {DOW_INDEX.map((letter, idx) => {
          const active = safeMask[idx] !== "-";
          const cls = active
            ? "bg-accent-gold text-text-oncard-dark"
            : "bg-bg-chip text-text-dim";
          return (
            <span
              key={idx}
              className={`w-4 h-4 rounded-full text-[10px] inline-flex items-center justify-center ${cls}`}
            >
              {letter}
            </span>
          );
        })}
      </div>
    );
  }

  // Large interactive variant
  return (
    <div className="flex flex-col gap-2">
      <div className="flex gap-2">
        {SHORTCUTS.map((s) => (
          <button
            key={s.label}
            type="button"
            onClick={() => onChange(s.mask)}
            className="text-[12px] text-text-muted hover:text-accent-gold"
          >
            {s.label}
          </button>
        ))}
      </div>
      <div className="inline-flex gap-1">
        {DOW_INDEX.map((letter, idx) => {
          const active = safeMask[idx] !== "-";
          const cls = active
            ? "bg-accent-gold text-text-oncard-dark"
            : "bg-bg-chip text-text-dim hover:bg-border-subtle";
          return (
            <button
              key={idx}
              type="button"
              aria-pressed={active}
              aria-label={`Toggle day ${idx + 1}`}
              onClick={() => onChange(toggleAt(safeMask, idx))}
              className={`w-8 h-8 rounded-full text-[11px] inline-flex items-center justify-center transition-colors ${cls}`}
            >
              {letter}
            </button>
          );
        })}
      </div>
    </div>
  );
}
