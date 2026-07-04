import { useEffect, useMemo, useRef, useState } from "react";
import { createTask, parseTask } from "../api/tasks";
import { useGoals } from "../hooks/useGoals";
import { lifeAreaLabel } from "../lib/lifeArea";
import type { ParsedTask } from "../types/api";
import {
  CyclePill,
  EstimatePill,
  GoalSelectPill,
  SelectPill,
  pillBase,
} from "./pills";

const PRIORITIES = [1, 2, 3, 4, 5] as const;
const EFFORT_LEVELS = ["light", "medium", "heavy"] as const;
const EFFORT_CATEGORIES = [
  "deep_work",
  "errand",
  "admin",
  "creative",
  "social",
  "exercise",
] as const;
const LIFE_AREAS = ["work", "personal"] as const;

interface Props {
  onClose: () => void;
  onCreated: () => void;
}

export function QuickAddModal({ onClose, onCreated }: Props) {
  const [text, setText] = useState("");
  const [preview, setPreview] = useState<ParsedTask | null>(null);
  const [parsing, setParsing] = useState(false);
  const [scheduleDate, setScheduleDate] = useState("");
  const [scheduleTime, setScheduleTime] = useState("");
  const [priority, setPriority] = useState(3);
  const [estimate, setEstimate] = useState<number | null>(null);
  const [effortLevel, setEffortLevel] = useState<string | null>(null);
  const [effortCategory, setEffortCategory] = useState<string | null>(null);
  const [dueDate, setDueDate] = useState("");
  const [goalId, setGoalId] = useState<string | null>(null);
  const [lifeArea, setLifeArea] =
    useState<(typeof LIFE_AREAS)[number]>("personal");
  const [lifeAreaTouched, setLifeAreaTouched] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const { data: goalList = [] } = useGoals();
  const activeGoals = useMemo(
    () => goalList.filter((g) => g.status !== "completed"),
    [goalList],
  );
  const goalLifeAreaById = useMemo(
    () =>
      new Map(goalList.map((goal) => [goal.id, goal.life_area ?? "personal"])),
    [goalList],
  );

  function defaultLifeAreaForGoal(
    goalId: string | null,
  ): (typeof LIFE_AREAS)[number] {
    if (!goalId) return "personal";
    return goalLifeAreaById.get(goalId) ?? "personal";
  }

  useEffect(() => {
    inputRef.current?.focus();
  }, []);

  useEffect(() => {
    function handleKey(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    document.addEventListener("keydown", handleKey);
    return () => document.removeEventListener("keydown", handleKey);
  }, [onClose]);

  async function handleParse() {
    if (!text.trim()) return;
    setParsing(true);
    try {
      const parsed = await parseTask(text);
      setPreview(parsed);
      setPriority(parsed.priority);
      setEstimate(parsed.estimated_minutes);
      setEffortLevel(parsed.effort_level);
      setEffortCategory(parsed.effort_category);
      setDueDate(parsed.due_date ?? "");
      setGoalId(parsed.goal_id ?? null);
      setLifeArea(parsed.life_area ?? defaultLifeAreaForGoal(parsed.goal_id));
      setLifeAreaTouched(false);
      if (parsed.scheduled_date) setScheduleDate(parsed.scheduled_date);
      if (parsed.scheduled_time) setScheduleTime(parsed.scheduled_time);
    } finally {
      setParsing(false);
    }
  }

  async function handleConfirm() {
    if (!preview) return;
    await createTask({
      title: preview.title,
      description: preview.description ?? undefined,
      priority,
      due_date: dueDate || undefined,
      goal_id: goalId ?? undefined,
      life_area: lifeArea,
      estimated_minutes: estimate ?? undefined,
      effort_level: effortLevel ?? undefined,
      effort_category: effortCategory ?? undefined,
      scheduled_date: scheduleDate || undefined,
      scheduled_time: scheduleTime || undefined,
    });
    onCreated();
  }

  const formatCategory = (v: string) => v.replace(/_/g, " ");

  return (
    <div
      className="fixed inset-0 bg-black/20 flex items-center justify-center z-50"
      onClick={onClose}
    >
      <div
        className="bg-bg-card border border-border-default rounded-lg w-[480px] shadow-lg"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex justify-between items-center p-5 border-b border-border-subtle">
          <h2 className="font-serif text-lg font-normal">Add Task</h2>
          <button
            onClick={onClose}
            className="text-text-dim hover:text-text-primary text-lg"
          >
            ✕
          </button>
        </div>

        <div className="p-5 space-y-4">
          <div className="flex gap-2 items-stretch">
            <input
              ref={inputRef}
              value={text}
              onChange={(e) => {
                setText(e.target.value);
                if (preview) setPreview(null);
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !preview) handleParse();
                if (e.key === "Enter" && preview) handleConfirm();
              }}
              placeholder='Type naturally: "call amma tomorrow ~15m"'
              className="flex-1 border border-border-default rounded px-3 py-2 text-[13px] bg-bg-page focus:outline-none focus:border-border-focus"
            />
            {!preview && (
              <button
                type="button"
                onClick={handleParse}
                disabled={!text.trim() || parsing}
                className="bg-text-primary text-bg-page px-4 py-2 rounded text-xs font-medium disabled:opacity-50"
              >
                {parsing ? "Parsing…" : "Parse"}
              </button>
            )}
          </div>

          {preview && (
            <div className="bg-bg-page border border-border-subtle rounded-lg p-4 space-y-3">
              <p className="text-[14px] text-text-primary font-medium">
                {preview.title}
              </p>

              {preview.description && (
                <p className="text-[12px] text-text-muted">
                  {preview.description}
                </p>
              )}

              <div className="flex flex-wrap gap-1.5 items-center">
                <CyclePill
                  value={priority}
                  options={PRIORITIES}
                  format={(v) => `P${v}`}
                  onChange={setPriority}
                />
                <EstimatePill value={estimate} onChange={setEstimate} />
                <SelectPill
                  value={effortLevel as (typeof EFFORT_LEVELS)[number] | null}
                  options={EFFORT_LEVELS}
                  format={(v) => v}
                  onChange={setEffortLevel}
                />
                <SelectPill
                  value={
                    effortCategory as (typeof EFFORT_CATEGORIES)[number] | null
                  }
                  options={EFFORT_CATEGORIES}
                  format={formatCategory}
                  onChange={setEffortCategory}
                />
                <GoalSelectPill
                  goals={activeGoals}
                  value={goalId}
                  onChange={(nextGoalId) => {
                    setGoalId(nextGoalId);
                    if (!lifeAreaTouched) {
                      setLifeArea(defaultLifeAreaForGoal(nextGoalId));
                    }
                  }}
                  placeholder="goal"
                />
                <SelectPill
                  value={lifeArea}
                  options={LIFE_AREAS}
                  format={lifeAreaLabel}
                  onChange={(nextLifeArea) => {
                    setLifeArea(nextLifeArea);
                    setLifeAreaTouched(true);
                  }}
                />
                <div className="relative">
                  <input
                    type="date"
                    value={dueDate}
                    onChange={(e) => setDueDate(e.target.value)}
                    className={`${pillBase} bg-bg-chip text-text-muted w-[110px] border-none outline-none`}
                    title="Due date"
                  />
                </div>
              </div>

              {preview.ai_reasoning && (
                <p className="text-[11px] text-text-dim italic">
                  {preview.ai_reasoning}
                </p>
              )}

              <div className="border-t border-border-subtle pt-3 space-y-2">
                <p className="text-[10px] uppercase tracking-wider text-text-dim">
                  Schedule (optional)
                </p>
                <div className="flex gap-2">
                  <input
                    type="date"
                    value={scheduleDate}
                    onChange={(e) => setScheduleDate(e.target.value)}
                    className="flex-1 border border-border-default rounded px-2 py-1.5 text-xs bg-bg-page"
                  />
                  <input
                    type="time"
                    value={scheduleTime}
                    onChange={(e) => setScheduleTime(e.target.value)}
                    className="w-[120px] border border-border-default rounded px-2 py-1.5 text-xs bg-bg-page"
                  />
                </div>
              </div>

              <div className="flex gap-2 pt-1">
                <button
                  onClick={handleConfirm}
                  className="bg-text-primary text-bg-page px-4 py-2 rounded text-xs font-medium"
                >
                  {scheduleDate ? "Add & Schedule" : "Add to Backlog"}
                </button>
                <button
                  onClick={() => {
                    setPreview(null);
                    setScheduleDate("");
                    setScheduleTime("");
                  }}
                  className="border border-border-default text-text-muted px-4 py-2 rounded text-xs"
                >
                  Re-edit
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
