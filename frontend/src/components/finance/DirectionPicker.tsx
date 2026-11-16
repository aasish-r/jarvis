import { useRef, type KeyboardEvent } from "react";
import { Button } from "../../ui";
import type { FinanceTransactionDirection } from "../../types/finance";
import { DIRECTION_LABELS, DIRECTIONS } from "./ledger";

interface Props {
  value: FinanceTransactionDirection;
  onChange(next: FinanceTransactionDirection): void;
  label?: string;
}

const STEP: Record<string, number> = {
  ArrowRight: 1,
  ArrowDown: 1,
  ArrowLeft: -1,
  ArrowUp: -1,
};

/**
 * The one transaction-type control: Expense · Refund · Income · Transfer ·
 * Investment · Family. Family is money to or from family, on either side: it
 * keeps the side of the type it replaces. A radio group with a roving tab stop — Tab lands on the chosen
 * type, arrow keys move (and choose) within the group.
 */
export function DirectionPicker({ value, onChange, label = "Type" }: Props) {
  const buttons = useRef<(HTMLButtonElement | null)[]>([]);

  function onKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    const step = STEP[event.key];
    if (!step) return;
    event.preventDefault();
    const next = (index + step + DIRECTIONS.length) % DIRECTIONS.length;
    onChange(DIRECTIONS[next]);
    buttons.current[next]?.focus();
  }

  return (
    <div role="radiogroup" aria-label={label} className="flex flex-wrap gap-1">
      {DIRECTIONS.map((direction, index) => (
        <Button
          key={direction}
          ref={(node) => {
            buttons.current[index] = node;
          }}
          size="sm"
          role="radio"
          aria-checked={value === direction}
          tabIndex={value === direction ? 0 : -1}
          variant={value === direction ? "primary" : "ghost"}
          onClick={() => onChange(direction)}
          onKeyDown={(event) => onKeyDown(event, index)}
        >
          {DIRECTION_LABELS[direction]}
        </Button>
      ))}
    </div>
  );
}
