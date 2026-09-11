import { useState } from "react";
import { Button, Input, Popover } from "../ui";

interface Props {
  x: number;
  y: number;
  onConfirm: (reason: string | null) => void;
  onCancel: () => void;
}

export function SkipReasonPopover({ x, y, onConfirm, onCancel }: Props) {
  const [reason, setReason] = useState("");

  return (
    <Popover
      open
      onClose={onCancel}
      x={x}
      y={y}
      role="dialog"
      padded={false}
      className="w-[260px] space-y-2 p-3"
    >
      <label className="block text-tiny uppercase tracking-wider text-text-dim">
        Skip reason (optional)
      </label>
      <Input
        autoFocus
        type="text"
        value={reason}
        onChange={(e) => setReason(e.target.value)}
        placeholder="Why skip?"
        onKeyDown={(e) => {
          if (e.key === "Enter") onConfirm(reason.trim() || null);
        }}
      />
      <div className="flex justify-end gap-2">
        <Button variant="ghost" size="sm" onClick={onCancel}>
          Cancel
        </Button>
        <Button size="sm" onClick={() => onConfirm(reason.trim() || null)}>
          Skip
        </Button>
      </div>
    </Popover>
  );
}
