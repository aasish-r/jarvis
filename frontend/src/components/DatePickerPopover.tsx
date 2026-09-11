import { useState } from "react";
import DatePicker from "react-datepicker";
import "react-datepicker/dist/react-datepicker.css";
import { Button, Popover } from "../ui";

interface Props {
  x: number;
  y: number;
  onConfirm: (isoDate: string) => void;
  onCancel: () => void;
}

function toIso(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

export function DatePickerPopover({ x, y, onConfirm, onCancel }: Props) {
  const [date, setDate] = useState<Date | null>(new Date());

  return (
    <Popover
      open
      onClose={onCancel}
      x={x}
      y={y}
      role="dialog"
      padded={false}
      className="p-3"
    >
      <DatePicker
        selected={date}
        onChange={(d: Date | null) => setDate(d)}
        inline
      />
      <div className="mt-2 flex justify-end gap-2">
        <Button variant="ghost" size="sm" onClick={onCancel}>
          Cancel
        </Button>
        <Button
          size="sm"
          disabled={!date}
          onClick={() => date && onConfirm(toIso(date))}
        >
          Schedule
        </Button>
      </div>
    </Popover>
  );
}
