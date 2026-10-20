import { useState } from "react";
import type { CoachingReason } from "../types/coaching";
import { COACHING_REASONS } from "../lib/coachingReasons";
import { Button, Modal, OptionRow, Text, Textarea } from "../ui";

interface Props {
  open: boolean;
  title: string;
  pending?: boolean;
  onCancel(): void;
  onConfirm(reason: CoachingReason, note?: string): void;
}

/**
 * The reason picker (#182/#186). Eight rows in the design record's order,
 * no default, and backing out writes nothing: an outcome without a reason is
 * not a resolution, so the sheet cannot submit one.
 */
export function ReasonSheet({
  open,
  title,
  pending = false,
  onCancel,
  onConfirm,
}: Props) {
  const [selected, setSelected] = useState<CoachingReason | null>(null);
  const [note, setNote] = useState("");

  function close() {
    setSelected(null);
    setNote("");
    onCancel();
  }

  function submit() {
    if (!selected) return;
    const trimmed = note.trim();
    onConfirm(selected, trimmed || undefined);
    setSelected(null);
    setNote("");
  }

  return (
    <Modal
      open={open}
      onClose={close}
      title={title}
      eyebrow="Why"
      size="md"
      footer={
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={close} disabled={pending}>
            Cancel
          </Button>
          <Button
            variant="gold"
            onClick={submit}
            disabled={!selected}
            loading={pending}
          >
            Save
          </Button>
        </div>
      }
    >
      <div role="radiogroup" aria-label="Reason" className="space-y-1">
        {COACHING_REASONS.map((spec) => {
          const active = selected === spec.reason;
          return (
            <OptionRow
              key={spec.reason}
              role="radio"
              aria-checked={active}
              selected={active}
              onClick={() => setSelected(spec.reason)}
            >
              <Text as="span" variant="body">
                {spec.label}
              </Text>
              <Text as="span" variant="muted">
                {spec.meaning}
              </Text>
            </OptionRow>
          );
        })}
      </div>
      <label className="mt-4 block" htmlFor="coaching-reason-note">
        <Text as="span" variant="label">
          Anything else? (optional)
        </Text>
        <Textarea
          id="coaching-reason-note"
          name="coaching-reason-note"
          className="mt-1"
          rows={2}
          value={note}
          onChange={(event) => setNote(event.target.value)}
        />
      </label>
    </Modal>
  );
}
