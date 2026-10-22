import { useState } from "react";
import type {
  Guideline,
  GuidelineCreate,
  GuidelinePatch,
} from "../types/guidelines";
import { Button, Modal } from "../ui";
import { DowChipPicker } from "./DowChipPicker";

interface Props {
  open: boolean;
  mode: "create" | "edit";
  initial?: Guideline;
  onClose: () => void;
  onSave: (payload: GuidelineCreate | GuidelinePatch) => Promise<void>;
}

function modalTitle(mode: "create" | "edit"): string {
  return mode === "create" ? "New guideline" : "Edit guideline";
}

function defaultText(initial?: Guideline): string {
  return initial?.text ?? "";
}

export function GuidelineModal(props: Props) {
  if (!props.open) return null;
  return <GuidelineModalInner {...props} />;
}

function GuidelineModalInner({ mode, initial, onClose, onSave }: Props) {
  const [text, setText] = useState(defaultText(initial));
  const [dowMask, setDowMask] = useState(initial?.dow_mask ?? "MTWTFSS");
  const [isHard, setIsHard] = useState(initial?.is_hard ?? false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);

  function validate(): Record<string, string> {
    const errs: Record<string, string> = {};
    if (!text.trim()) errs.text = "Write the guideline text.";
    if (!dowMask.split("").some((c) => c !== "-"))
      errs.dow = "Pick at least one day.";
    return errs;
  }

  function buildPayload(): GuidelineCreate | GuidelinePatch {
    return {
      text: text.trim(),
      is_hard: isHard,
      dow_mask: dowMask,
    };
  }

  async function handleSave() {
    const errs = validate();
    setErrors(errs);
    if (Object.keys(errs).length > 0) return;

    setSaving(true);
    try {
      await onSave(buildPayload());
      onClose();
    } catch (err) {
      console.error("GuidelineModal save failed", err);
    } finally {
      setSaving(false);
    }
  }

  const hasErrors = Object.keys(errors).length > 0;
  const saveLabel = mode === "create" ? "Add guideline" : "Save changes";

  return (
    <Modal
      open
      onClose={onClose}
      title={modalTitle(mode)}
      size="lg"
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button onClick={handleSave} loading={saving}>
            {saveLabel}
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <div>
          <label
            htmlFor="gm-generic-text"
            className="mb-1 block text-xs text-text-secondary"
          >
            Guideline text
          </label>
          <textarea
            id="gm-generic-text"
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="e.g. No social media before 6pm, or Keep lunch block under 45 minutes"
            rows={3}
            className={
              hasErrors && errors.text
                ? "w-full resize-y rounded border border-accent-red bg-bg-page px-3 py-1.5 text-body-sm focus:border-accent-red focus:outline-none"
                : "w-full resize-y rounded border border-border-default bg-bg-page px-3 py-1.5 text-body-sm focus:border-border-focus focus:outline-none"
            }
          />
          {errors.text && (
            <p className="mt-1 text-label text-accent-red">{errors.text}</p>
          )}
        </div>

        <div>
          <span className="mb-1 block text-xs text-text-secondary">
            Days this applies
          </span>
          <DowChipPicker mask={dowMask} onChange={setDowMask} size="lg" />
          {errors.dow && (
            <p className="mt-1 text-label text-accent-red">{errors.dow}</p>
          )}
        </div>

        <div className="flex items-center justify-between gap-3 rounded-md border border-border-subtle bg-bg-edit p-3">
          <div>
            <p className="text-body-sm font-medium text-text-primary">
              Make this a hard rule
            </p>
            <p className="mt-0.5 text-xs text-text-muted">
              AI plans that violate it will be rejected (vs warned).
            </p>
          </div>
          <button
            type="button"
            role="switch"
            aria-checked={isHard}
            aria-label="Make this a hard rule"
            onClick={() => setIsHard((v) => !v)}
            className={
              isHard
                ? "relative h-6 w-10 rounded-full bg-accent-red/20 transition-colors"
                : "relative h-6 w-10 rounded-full bg-bg-chip transition-colors"
            }
          >
            <span
              className={
                isHard
                  ? "absolute left-4 top-0.5 h-5 w-5 rounded-full bg-bg-card shadow-sm transition-transform"
                  : "absolute left-0.5 top-0.5 h-5 w-5 rounded-full bg-bg-card shadow-sm transition-transform"
              }
            />
          </button>
        </div>
      </div>
    </Modal>
  );
}
