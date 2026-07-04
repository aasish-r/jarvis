import { useEffect, useState } from "react";
import type {
  EffortCategory,
  Guideline,
  GuidelineCreate,
  GuidelineKind,
  GuidelinePatch,
  RuleParams,
  RuleType,
  TimeBudgetParams,
  GenericParams,
} from "../types/api";
import { DowChipPicker } from "./DowChipPicker";

const EFFORT_CATEGORIES: EffortCategory[] = [
  "deep_work",
  "errand",
  "admin",
  "creative",
  "social",
  "exercise",
];

const CATEGORY_LABEL: Record<EffortCategory, string> = {
  deep_work: "Deep work",
  errand: "Errand",
  admin: "Admin",
  creative: "Creative",
  social: "Social",
  exercise: "Exercise",
};

const RULE_TYPES: { value: RuleType; label: string }[] = [
  { value: "no_meetings_before", label: "No meetings before" },
  { value: "no_meetings_after", label: "No meetings after" },
  { value: "protect_block", label: "Protect block" },
];

// Kind-tab pill styling — matches sketch-findings forms.md §kind-tabs:
// idle = transparent on bg-chip cluster (text-muted); active = bg-bg-card +
// shadow-sm + text-primary. UI-SPEC §Color reserves accent-gold for the
// exhaustive list at lines 81-88; kind tabs (and their period / rule-type
// derivatives) are NOT in that list, so we use the canonical kind-tabs
// styling rather than gold-pale + ring-gold.
const pillBase =
  "px-3 py-1 rounded-full text-[12px] cursor-pointer select-none transition-colors";
const pillIdle = `${pillBase} bg-transparent text-text-muted hover:text-text-primary`;
const pillActive = `${pillBase} bg-bg-card text-text-primary shadow-sm`;

interface Props {
  open: boolean;
  mode: "create" | "edit";
  kind: GuidelineKind;
  initial?: Guideline;
  onClose: () => void;
  onSave: (payload: GuidelineCreate | GuidelinePatch) => Promise<void>;
}

function modalTitle(mode: "create" | "edit", kind: GuidelineKind): string {
  if (mode === "edit") return "Edit guideline";
  if (kind === "generic") return "New custom guideline";
  return kind === "time_budget" ? "New time budget" : "New rule";
}

function defaultsForKind(
  kind: GuidelineKind,
  initial: Guideline | undefined,
): {
  category: EffortCategory;
  target_minutes: number;
  period: "daily" | "weekly";
  ruleType: RuleType;
  start_time: string;
  end_time: string;
  dow_mask: string;
  is_hard: boolean;
  text: string;
} {
  const initParams = initial?.params;
  if (kind === "time_budget" && initParams?.kind === "time_budget") {
    return {
      category: initParams.category,
      target_minutes: initParams.target_minutes,
      period: initParams.period,
      ruleType: "no_meetings_before",
      start_time: "",
      end_time: "",
      dow_mask: initial?.dow_mask ?? "MTWTFSS",
      is_hard: initial?.is_hard ?? false,
      text: "",
    };
  }
  if (kind === "rule" && initParams?.kind === "rule") {
    return {
      category: "deep_work",
      target_minutes: 240,
      period: "daily",
      ruleType: initParams.type,
      start_time: initParams.start_time ?? "",
      end_time: initParams.end_time ?? "",
      dow_mask: initial?.dow_mask ?? "MTWTFSS",
      is_hard: initial?.is_hard ?? false,
      text: "",
    };
  }
  if (kind === "generic" && initParams?.kind === "generic") {
    return {
      category: "deep_work",
      target_minutes: 240,
      period: "daily",
      ruleType: "no_meetings_before",
      start_time: "",
      end_time: "",
      dow_mask: initial?.dow_mask ?? "MTWTFSS",
      is_hard: initial?.is_hard ?? false,
      text: initParams.text,
    };
  }
  return {
    category: "deep_work",
    target_minutes: 240,
    period: "daily",
    ruleType: "no_meetings_before",
    start_time: "",
    end_time: "",
    dow_mask: "MTWTFSS",
    is_hard: false,
    text: "",
  };
}

export function GuidelineModal(props: Props) {
  if (!props.open) return null;
  return <GuidelineModalInner {...props} />;
}

function GuidelineModalInner({ mode, kind, initial, onClose, onSave }: Props) {
  // Modal is always freshly mounted when open, so initial state is correct
  // without an effect-based reset (avoids react-hooks/set-state-in-effect).
  const d = defaultsForKind(kind, initial);
  const [category, setCategory] = useState<EffortCategory>(d.category);
  const [targetMinutes, setTargetMinutes] = useState(d.target_minutes);
  const [period, setPeriod] = useState<"daily" | "weekly">(d.period);
  const [ruleType, setRuleType] = useState<RuleType>(d.ruleType);
  const [startTime, setStartTime] = useState(d.start_time);
  const [endTime, setEndTime] = useState(d.end_time);
  const [dowMask, setDowMask] = useState(d.dow_mask);
  const [isHard, setIsHard] = useState(d.is_hard);
  const [text, setText] = useState(d.text);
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
    if (kind === "time_budget") {
      if (!(targetMinutes > 0)) errs.target = "Set a target greater than 0.";
    } else if (kind === "rule") {
      if (ruleType === "no_meetings_before") {
        if (!endTime.trim()) errs.time = "Set a time for this rule.";
      } else if (ruleType === "no_meetings_after") {
        if (!startTime.trim()) errs.time = "Set a time for this rule.";
      } else {
        // protect_block
        if (!startTime.trim() || !endTime.trim()) {
          errs.time = "Set a time for this rule.";
        } else if (endTime <= startTime) {
          errs.time = "End time must be after start time.";
        }
      }
    } else if (kind === "generic") {
      if (!text.trim()) {
        errs.text = "Guideline text cannot be empty.";
      }
    }
    if (!dowMask.split("").some((c) => c !== "-")) {
      errs.dow = "Pick at least one day.";
    }
    return errs;
  }

  function buildPayload(): GuidelineCreate | GuidelinePatch {
    if (kind === "time_budget") {
      const params: TimeBudgetParams = {
        kind: "time_budget",
        category,
        target_minutes: targetMinutes,
        period,
      };
      return {
        kind,
        params,
        is_hard: isHard,
        dow_mask: dowMask,
      };
    }
    if (kind === "generic") {
      const params: GenericParams = {
        kind: "generic",
        text,
      };
      return {
        kind,
        params,
        is_hard: isHard,
        dow_mask: dowMask || "MTWTFSS",
      };
    }
    let params: RuleParams;
    if (ruleType === "no_meetings_before") {
      params = {
        kind: "rule",
        type: ruleType,
        end_time: endTime,
      };
    } else if (ruleType === "no_meetings_after") {
      params = {
        kind: "rule",
        type: ruleType,
        start_time: startTime,
      };
    } else {
      params = {
        kind: "rule",
        type: ruleType,
        start_time: startTime,
        end_time: endTime,
      };
    }
    return {
      kind,
      params,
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
      // Surface failures via revert in hook; log so they're visible during dev.
      // (UI-SPEC §State Inventory: mutation error revert is acceptable.)
      console.error("GuidelineModal save failed", err);
    } finally {
      setSaving(false);
    }
  }

  // Convert minutes ↔ hours for display
  const targetHours = targetMinutes / 60;

  function setTargetHours(h: number) {
    if (Number.isNaN(h)) {
      setTargetMinutes(0);
      return;
    }
    setTargetMinutes(Math.round(h * 60));
  }

  const saveLabel = saving
    ? "Saving…"
    : mode === "create"
      ? "Add guideline"
      : "Save changes";

  const hasErrors = Object.keys(errors).length > 0;

  // Tailwind JIT requires fully-literal class strings — branch with a ternary
  // returning one of two complete strings rather than interpolating tokens.
  function timeInputClass(hasError: boolean): string {
    return hasError
      ? "border border-accent-red rounded px-2 py-1.5 text-[13px] bg-bg-page focus:outline-none focus:border-accent-red"
      : "border border-border-default rounded px-2 py-1.5 text-[13px] bg-bg-page focus:outline-none focus:border-border-focus";
  }

  function targetInputClass(hasError: boolean): string {
    return hasError
      ? "border border-accent-red rounded px-2 py-1.5 text-[13px] bg-bg-page focus:outline-none focus:border-accent-red w-24"
      : "border border-border-default rounded px-2 py-1.5 text-[13px] bg-bg-page focus:outline-none focus:border-border-focus w-24";
  }

  return (
    <div
      className="fixed inset-0 bg-black/35 flex items-center justify-center z-50"
      onClick={onClose}
    >
      <div
        className="bg-bg-card border border-border-default rounded-lg shadow-lg p-6"
        style={{ width: "min(640px, 92vw)" }}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between mb-4">
          <h2 className="font-serif text-[18px] font-normal text-text-primary leading-[1.2]">
            {modalTitle(mode, kind)}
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

        {/* Kind tabs (D-11 kind-locked) — sketch forms.md §kind-tabs cluster */}
        <div className="bg-bg-chip rounded-full p-1 inline-flex gap-1 mb-5">
          <button
            type="button"
            disabled={kind !== "time_budget"}
            className={
              kind === "time_budget"
                ? pillActive
                : `${pillIdle} opacity-50 cursor-not-allowed`
            }
            aria-pressed={kind === "time_budget"}
          >
            ⏱ Time budget
          </button>
          <button
            type="button"
            disabled={kind !== "rule"}
            className={
              kind === "rule"
                ? pillActive
                : `${pillIdle} opacity-50 cursor-not-allowed`
            }
            aria-pressed={kind === "rule"}
          >
            ⛔ Rule
          </button>
          <button
            type="button"
            disabled={kind !== "generic"}
            className={
              kind === "generic"
                ? pillActive
                : `${pillIdle} opacity-50 cursor-not-allowed`
            }
            aria-pressed={kind === "generic"}
          >
            📝 Custom
          </button>
        </div>

        <div className="space-y-5">
          {kind === "time_budget" ? (
            <>
              {/* Category */}
              <div>
                <label
                  htmlFor="gm-category"
                  className="block text-[12px] text-text-secondary mb-1"
                >
                  Category
                </label>
                <select
                  id="gm-category"
                  value={category}
                  onChange={(e) =>
                    setCategory(e.target.value as EffortCategory)
                  }
                  className="border border-border-default rounded px-2 py-1.5 text-[13px] bg-bg-page focus:outline-none focus:border-border-focus w-full"
                >
                  {EFFORT_CATEGORIES.map((c) => (
                    <option key={c} value={c}>
                      {CATEGORY_LABEL[c]}
                    </option>
                  ))}
                </select>
              </div>

              {/* Period tabs — sketch forms.md §kind-tabs cluster (period uses
                  same kind-tabs visual per HTML structure §line 181) */}
              <div>
                <span className="block text-[12px] text-text-secondary mb-1">
                  Period
                </span>
                <div className="bg-bg-chip rounded-full p-1 inline-flex gap-1">
                  <button
                    type="button"
                    aria-pressed={period === "daily"}
                    onClick={() => setPeriod("daily")}
                    className={period === "daily" ? pillActive : pillIdle}
                  >
                    Daily
                  </button>
                  <button
                    type="button"
                    aria-pressed={period === "weekly"}
                    onClick={() => setPeriod("weekly")}
                    className={period === "weekly" ? pillActive : pillIdle}
                  >
                    Weekly
                  </button>
                </div>
              </div>

              {/* Target */}
              <div>
                <label
                  htmlFor="gm-target"
                  className="block text-[12px] text-text-secondary mb-1"
                >
                  Target
                </label>
                <div className="flex items-center gap-2">
                  <input
                    id="gm-target"
                    type="number"
                    min="0.25"
                    step="0.25"
                    value={targetHours}
                    onChange={(e) => setTargetHours(parseFloat(e.target.value))}
                    aria-describedby={
                      errors.target ? "gm-target-error" : undefined
                    }
                    className={targetInputClass(Boolean(errors.target))}
                  />
                  <span className="text-[12px] text-text-muted">
                    hours per {period === "daily" ? "day" : "week"}
                  </span>
                </div>
                {errors.target && (
                  <p
                    id="gm-target-error"
                    className="text-[12px] text-accent-red mt-1"
                  >
                    {errors.target}
                  </p>
                )}
              </div>
            </>
          ) : kind === "rule" ? (
            <>
              {/* Rule type tabs — sketch forms.md §kind-tabs cluster */}
              <div>
                <span className="block text-[12px] text-text-secondary mb-1">
                  Rule type
                </span>
                <div className="bg-bg-chip rounded-full p-1 inline-flex gap-1 flex-wrap">
                  {RULE_TYPES.map((rt) => (
                    <button
                      key={rt.value}
                      type="button"
                      aria-pressed={ruleType === rt.value}
                      onClick={() => setRuleType(rt.value)}
                      className={ruleType === rt.value ? pillActive : pillIdle}
                    >
                      {rt.label}
                    </button>
                  ))}
                </div>
              </div>

              {/* Adaptive time inputs */}
              {ruleType === "no_meetings_before" && (
                <div>
                  <label
                    htmlFor="gm-end-time"
                    className="block text-[12px] text-text-secondary mb-1"
                  >
                    Cutoff time
                  </label>
                  <input
                    id="gm-end-time"
                    type="time"
                    value={endTime}
                    onChange={(e) => setEndTime(e.target.value)}
                    aria-describedby={
                      errors.time ? "gm-time-error" : "gm-time-helper"
                    }
                    className={timeInputClass(Boolean(errors.time))}
                  />
                  <p
                    id="gm-time-helper"
                    className="text-[12px] text-text-muted mt-1"
                  >
                    No meetings will be scheduled before this time.
                  </p>
                  {errors.time && (
                    <p
                      id="gm-time-error"
                      className="text-[12px] text-accent-red mt-1"
                    >
                      {errors.time}
                    </p>
                  )}
                </div>
              )}
              {ruleType === "no_meetings_after" && (
                <div>
                  <label
                    htmlFor="gm-start-time"
                    className="block text-[12px] text-text-secondary mb-1"
                  >
                    Cutoff time
                  </label>
                  <input
                    id="gm-start-time"
                    type="time"
                    value={startTime}
                    onChange={(e) => setStartTime(e.target.value)}
                    aria-describedby={
                      errors.time ? "gm-time-error" : "gm-time-helper"
                    }
                    className={timeInputClass(Boolean(errors.time))}
                  />
                  <p
                    id="gm-time-helper"
                    className="text-[12px] text-text-muted mt-1"
                  >
                    No meetings will be scheduled after this time.
                  </p>
                  {errors.time && (
                    <p
                      id="gm-time-error"
                      className="text-[12px] text-accent-red mt-1"
                    >
                      {errors.time}
                    </p>
                  )}
                </div>
              )}
              {ruleType === "protect_block" && (
                <div>
                  <span className="block text-[12px] text-text-secondary mb-1">
                    Block window
                  </span>
                  <div className="flex items-center gap-3">
                    <div>
                      <label
                        htmlFor="gm-pb-start"
                        className="block text-[11px] text-text-muted mb-1"
                      >
                        Start
                      </label>
                      <input
                        id="gm-pb-start"
                        type="time"
                        value={startTime}
                        onChange={(e) => setStartTime(e.target.value)}
                        aria-describedby={
                          errors.time ? "gm-time-error" : "gm-time-helper"
                        }
                        className={timeInputClass(Boolean(errors.time))}
                      />
                    </div>
                    <div>
                      <label
                        htmlFor="gm-pb-end"
                        className="block text-[11px] text-text-muted mb-1"
                      >
                        End
                      </label>
                      <input
                        id="gm-pb-end"
                        type="time"
                        value={endTime}
                        onChange={(e) => setEndTime(e.target.value)}
                        aria-describedby={
                          errors.time ? "gm-time-error" : "gm-time-helper"
                        }
                        className={timeInputClass(Boolean(errors.time))}
                      />
                    </div>
                  </div>
                  <p
                    id="gm-time-helper"
                    className="text-[12px] text-text-muted mt-1"
                  >
                    Block this window from being scheduled over.
                  </p>
                  {errors.time && (
                    <p
                      id="gm-time-error"
                      className="text-[12px] text-accent-red mt-1"
                    >
                      {errors.time}
                    </p>
                  )}
                </div>
              )}
            </>
          ) : (
            <>
              {/* Generic text input/textarea */}
              <div>
                <label
                  htmlFor="gm-generic-text"
                  className="block text-[12px] text-text-secondary mb-1"
                >
                  Guideline description
                </label>
                <textarea
                  id="gm-generic-text"
                  value={text}
                  onChange={(e) => setText(e.target.value)}
                  placeholder="e.g. No social media before 6pm, or Keep lunch block under 45 minutes"
                  aria-describedby={
                    errors.text ? "gm-text-error" : undefined
                  }
                  rows={3}
                  className="border border-border-default rounded px-3 py-1.5 text-[13px] bg-bg-page focus:outline-none focus:border-border-focus w-full resize-y"
                />
                {errors.text && (
                  <p
                    id="gm-text-error"
                    className="text-[12px] text-accent-red mt-1"
                  >
                    {errors.text}
                  </p>
                )}
              </div>
            </>
          )}

          {/* dow input */}
          <div>
            <span className="block text-[12px] text-text-secondary mb-1">
              Days this applies
            </span>
            <DowChipPicker mask={dowMask} onChange={setDowMask} size="lg" />
            {errors.dow && (
              <p id="gm-dow-error" className="text-[12px] text-accent-red mt-1">
                {errors.dow}
              </p>
            )}
          </div>

          {/* Hard toggle */}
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
              className={`relative w-10 h-6 rounded-full transition-colors ${
                isHard ? "bg-accent-red" : "bg-bg-chip"
              }`}
            >
              <span
                className={`absolute top-0.5 left-0.5 w-5 h-5 rounded-full bg-bg-card shadow-sm transition-transform ${
                  isHard ? "translate-x-4" : ""
                }`}
              />
            </button>
          </div>
        </div>

        {hasErrors && (
          <div
            role="alert"
            className="bg-accent-red/10 text-accent-red border border-accent-red/30 rounded-md px-3 py-2 text-[12px] mt-4"
          >
            Couldn’t save — fix the highlighted fields.
          </div>
        )}

        {/* Footer */}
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
