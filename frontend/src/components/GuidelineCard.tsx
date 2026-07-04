import { useEffect, useRef, useState } from "react";
import type { Guideline, RuleParams, TimeBudgetParams, GenericParams } from "../types/api";
import { DowChipPicker } from "./DowChipPicker";

const CATEGORY_LABEL: Record<TimeBudgetParams["category"], string> = {
  deep_work: "Deep work",
  errand: "Errand",
  admin: "Admin",
  creative: "Creative",
  social: "Social",
  exercise: "Exercise",
};

const DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"] as const;

function dowLabel(mask: string): string {
  if (mask === "MTWTFSS") return "every day";
  if (mask === "MTWTF--") return "weekdays";
  if (mask === "-----SS") return "weekends";
  const active: string[] = [];
  for (let i = 0; i < mask.length && i < 7; i++) {
    if (mask[i] !== "-") active.push(DAY_NAMES[i]);
  }
  return active.join(", ");
}

function formatHours(target_minutes: number): string {
  const hours = target_minutes / 60;
  // Round to 1 decimal, but drop trailing .0 for integers
  const rounded = Math.round(hours * 10) / 10;
  return Number.isInteger(rounded) ? `${rounded}` : `${rounded.toFixed(1)}`;
}

function timeBudgetTitle(params: TimeBudgetParams): string {
  const friendly = CATEGORY_LABEL[params.category] ?? params.category;
  const periodWord = params.period === "daily" ? "day" : "week";
  return `${friendly} — ${formatHours(params.target_minutes)}h / ${periodWord}`;
}

function ruleTitle(params: RuleParams): string {
  switch (params.type) {
    case "no_meetings_before":
      return `No meetings before ${params.end_time ?? "—"}`;
    case "no_meetings_after":
      return `No meetings after ${params.start_time ?? "—"}`;
    case "protect_block":
      return `Protect ${params.start_time ?? "—"}–${params.end_time ?? "—"}`;
  }
}

interface Props {
  guideline: Guideline;
  onEdit: () => void;
  onTogglePill: () => void;
  onArchive: () => void;
}

export function GuidelineCard({
  guideline,
  onEdit,
  onTogglePill,
  onArchive,
}: Props) {
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!menuOpen) return;
    function close(e: MouseEvent) {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setMenuOpen(false);
      }
    }
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [menuOpen]);

  const isTimeBudget = guideline.kind === "time_budget";
  const isRule = guideline.kind === "rule";
  const title = isTimeBudget
    ? timeBudgetTitle(guideline.params as TimeBudgetParams)
    : isRule
      ? ruleTitle(guideline.params as RuleParams)
      : (guideline.params as GenericParams).text;

  const summary = isTimeBudget
    ? `${(guideline.params as TimeBudgetParams).period === "daily" ? "Daily" : "Weekly"} budget · applies ${dowLabel(guideline.dow_mask)}`
    : isRule
      ? `Scheduling rule · applies ${dowLabel(guideline.dow_mask)}`
      : `Custom guideline · applies ${dowLabel(guideline.dow_mask)}`;

  const cardBase =
    "bg-bg-card border border-border-default rounded-md p-4 cursor-pointer hover:border-accent-gold-soft transition-colors";
  const cardCls = guideline.is_hard
    ? `${cardBase} border-l-[3px] border-l-accent-red`
    : cardBase;

  const pillBase =
    "h-[22px] px-2 rounded-full text-[11px] tracking-[0.02em] inline-flex items-center";
  const hardPillCls = `${pillBase} bg-[rgba(194,90,62,0.10)] text-accent-red border border-accent-red`;
  const softPillCls = `${pillBase} bg-bg-chip text-text-muted hover:bg-[rgba(194,90,62,0.10)]`;

  const pillTitle = guideline.is_hard
    ? "Soften to warning — AI plans that violate it will surface a warning, not a block."
    : "Make this a hard rule — AI plans that violate it will be rejected.";

  const kindTag = isTimeBudget ? "BUDGET" : isRule ? "RULE" : "CUSTOM";

  return (
    <div role="article" className={cardCls} onClick={onEdit}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2 mb-1">
            <h3 className="text-sm font-medium text-text-primary truncate">
              {title}
            </h3>
            <span className="text-[10px] uppercase tracking-[0.06em] text-text-dim border border-border-default rounded-sm px-1">
              {kindTag}
            </span>
          </div>
          <p className="text-xs text-text-muted">{summary}</p>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <DowChipPicker
            mask={guideline.dow_mask}
            onChange={() => {}}
            size="sm"
          />
          <button
            type="button"
            aria-pressed={guideline.is_hard}
            aria-label={`Strictness: ${guideline.is_hard ? "hard" : "soft"}. Click to ${guideline.is_hard ? "soften to warning" : "make hard"}.`}
            title={pillTitle}
            onClick={(e) => {
              e.stopPropagation();
              onTogglePill();
            }}
            className={guideline.is_hard ? hardPillCls : softPillCls}
          >
            {guideline.is_hard ? "hard" : "soft"}
          </button>
          <div ref={menuRef} className="relative">
            <button
              type="button"
              aria-haspopup="menu"
              aria-expanded={menuOpen}
              aria-label="More actions"
              onClick={(e) => {
                e.stopPropagation();
                setMenuOpen((o) => !o);
              }}
              className="text-text-muted hover:text-text-primary px-1 text-base leading-none"
            >
              ⋯
            </button>
            {menuOpen && (
              <div
                role="menu"
                className="absolute top-full right-0 mt-1 bg-bg-card border border-border-default rounded-md shadow-floating z-10 py-1 min-w-[120px]"
                onClick={(e) => e.stopPropagation()}
              >
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setMenuOpen(false);
                    onEdit();
                  }}
                  className="block w-full text-left px-3 py-1.5 text-xs text-text-muted hover:bg-bg-chip"
                >
                  Edit
                </button>
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setMenuOpen(false);
                    onArchive();
                  }}
                  className="block w-full text-left px-3 py-1.5 text-xs text-text-muted hover:bg-bg-chip"
                >
                  Archive
                </button>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
