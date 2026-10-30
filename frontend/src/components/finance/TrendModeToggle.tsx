import { Button } from "../../ui";
import {
  TREND_MODE_LABELS,
  TREND_MODES,
  type TrendMode,
} from "../charts/spendingTrends";

interface Props {
  mode: TrendMode;
  onChange(mode: TrendMode): void;
}

/** The All / Regular / One-off filter, shared by the page card and the Pane. */
export function TrendModeToggle({ mode, onChange }: Props) {
  return (
    <div className="flex gap-1" role="group" aria-label="Spending filter">
      {TREND_MODES.map((option) => (
        <Button
          key={option}
          size="sm"
          variant={mode === option ? "primary" : "ghost"}
          aria-pressed={mode === option}
          onClick={() => onChange(option)}
        >
          {TREND_MODE_LABELS[option]}
        </Button>
      ))}
    </div>
  );
}
