import { useEffect, useState } from "react";
import type { Guideline, GuidelineCreate, GuidelinePatch } from "../types/api";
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

  useEffect(() => {
    function handleKey(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    document.addEventListener("keydown", handleKey);
    return () => document.removeEventListener("keydown", handleKey);
  }, [onClose]);

  function validate(): Record<string, string> {
    const errs: Record<string, string> = {};
    if (!text.trim()) errs.text = "Write the guideline text.";
    if (!dowMask.split("").some((c) => c !== "-")) errs.dow = "Pick at least one day.";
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
  const saveLabel = saving ? "Saving…" : mode === "create" ? "Add guideline" : "Save changes";

  return (
    <div
      className="fixed inset-0 bg-black/35 flex items-center justify-center z-50 px-4"
      onClick={onClose}
    >
      <div
        className="bg-bg-card border border-border-default rounded-lg shadow-lg p-5 w-full max-w-[560px]"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between mb-4">
          <h2 className="font-serif text-[18px] font-normal text-text-primary leading-[1.2]">
            {modalTitle(mode)}
          </h2>
          <button
            type="button"
            aria-label="Close"
            onClick={onClose}
            className="text-text-dim hover:text-text-primary text-lg"
          >
            ×
          </button>
        </div>

        <div className="space-y-4">
          <div>
            <label
              htmlFor="gm-generic-text"
              className="block text-[12px] text-text-secondary mb-1"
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
                  ? "border border-accent-red rounded px-3 py-1.5 text-[13px] bg-bg-page focus:outline-none focus:border-accent-red w-full resize-y"
                  : "border border-border-default rounded px-3 py-1.5 text-[13px] bg-bg-page focus:outline-none focus:border-border-focus w-full resize-y"
              }
            />
            {errors.text && (
              <p className="text-[11px] text-accent-red mt-1">{errors.text}</p>
            )}
          </div>

          <div>
            <span className="block text-[12px] text-text-secondary mb-1">
              Days this applies
            </span>
            <DowChipPicker mask={dowMask} onChange={setDowMask} size="lg" />
            {errors.dow && (
              <p className="text-[11px] text-accent-red mt-1">{errors.dow}</p>
            )}
          </div>

          <div className="bg-bg-edit border border-border-subtle rounded-md p-3 flex items-center justify-between gap-3">
            <div>
              <p className="text-[13px] font-medium text-text-primary">
                Make this a hard rule
              </p>
              <p className="text-[12px] text-text-muted mt-0.5">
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
                  ? "relative w-10 h-6 rounded-full transition-colors bg-accent-red/20"
                  : "relative w-10 h-6 rounded-full transition-colors bg-bg-chip"
              }
            >
              <span
                className={
                  isHard
                    ? "absolute top-0.5 left-4 w-5 h-5 rounded-full bg-bg-card shadow-sm transition-transform"
                    : "absolute top-0.5 left-0.5 w-5 h-5 rounded-full bg-bg-card shadow-sm transition-transform"
                }
              />
            </button>
          </div>
        </div>

        <div className="flex justify-end gap-2 mt-6 pt-3 border-t border-border-subtle">
          <button
            type="button"
            onClick={onClose}
            className="bg-transparent text-text-muted px-4 py-2 text-[12px] hover:text-text-primary"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={handleSave}
            disabled={saving}
            className="bg-bg-button-primary text-text-oncard-dark px-4 py-2 rounded-md text-[12px] font-medium disabled:opacity-70 hover:bg-bg-button-primary-hover"
          >
            {saveLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
