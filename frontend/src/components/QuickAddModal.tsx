import { useMemo, useRef, useState } from "react";
import {
  createTask,
  isQuotaCreatedResponse,
  isSeriesCreatedResponse,
  parseTask,
  similarTasksFromError,
} from "../api/tasks";
import { useGoals } from "../hooks/useGoals";
import { todayLocalIso } from "../lib/dates";
import { lifeAreaLabel } from "../lib/lifeArea";
import {
  cadenceLabel,
  defaultRecurrence,
  quotaLandingLabel,
  repeatDisplayLabel,
  taskRepeatPayload,
} from "../lib/recurrence";
import type { RecurrenceInput } from "../types/recurrence";
import type {
  ParsedTaskRepeat,
  ParsedTaskResponse,
  SimilarTaskSummary,
  TaskCreate,
  TaskQuotaCreatedResponse,
  TaskSeriesCreatedResponse,
} from "../types/tasks";
import { Button, Modal } from "../ui";
import { RepeatEditor } from "./RepeatEditor";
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

/** The first future occurrence, shown when a new repeat starts on a later day. */
function formatFirstOccurrence(iso: string): string {
  const parsed = new Date(`${iso}T12:00:00`);
  if (Number.isNaN(parsed.getTime())) return iso;
  return parsed.toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

/**
 * The editable draft a parsed repeat becomes for the shipped RepeatEditor.
 *
 * The parser already drops unusable rules; this only fills the editor's shape
 * and re-checks the frequency-specific fields, so a weak guess still degrades
 * to "no repeat" instead of blocking quick-add. The user can then adjust the
 * rule in the same repeat control before confirming.
 */
function parsedRepeatToInput(rule: ParsedTaskRepeat): RecurrenceInput | null {
  if (
    rule.freq !== "daily" &&
    rule.freq !== "weekly" &&
    rule.freq !== "monthly"
  ) {
    return null;
  }
  const weekdays = (rule.weekdays ?? []).filter(
    (day) => Number.isInteger(day) && day >= 0 && day <= 6,
  );
  const monthDay =
    typeof rule.month_day === "number" &&
    rule.month_day >= 1 &&
    rule.month_day <= 31
      ? rule.month_day
      : null;
  if (rule.freq === "weekly" && weekdays.length === 0) return null;
  if (rule.freq === "monthly" && monthDay === null) return null;
  return {
    freq: rule.freq,
    interval:
      typeof rule.interval === "number" && rule.interval >= 1
        ? rule.interval
        : 1,
    weekdays: rule.freq === "weekly" ? weekdays : [],
    month_day: rule.freq === "monthly" ? monthDay : null,
    until: rule.until ?? null,
    count:
      typeof rule.count === "number" &&
      Number.isInteger(rule.count) &&
      rule.count >= 1
        ? rule.count
        : null,
  };
}

interface Props {
  onClose: () => void;
  onCreated: () => void;
  /**
   * Open an existing task that the create route flagged as similar. A rejected
   * promise is reported inside the candidates panel and the draft stays open.
   */
  onOpenTask?: (taskId: string) => void | Promise<void>;
  /**
   * Pre-fill the draft's goal (for example, from a goal card's "Add
   * commitment"). Pre-fill only: the goal chip stays editable and a parse that
   * names a different goal wins.
   */
  initialGoalId?: string | null;
  /** Pre-fill the draft's text input; no parse happens until the user asks. */
  initialTitle?: string;
}

export function QuickAddModal({
  onClose,
  onCreated,
  onOpenTask,
  initialGoalId = null,
  initialTitle = "",
}: Props) {
  const [text, setText] = useState(initialTitle);
  const [preview, setPreview] = useState<ParsedTaskResponse | null>(null);
  const [parsing, setParsing] = useState(false);
  const [scheduleDate, setScheduleDate] = useState("");
  const [scheduleTime, setScheduleTime] = useState("");
  const [priority, setPriority] = useState(3);
  const [estimate, setEstimate] = useState<number | null>(null);
  const [effortLevel, setEffortLevel] = useState<string | null>(null);
  const [effortCategory, setEffortCategory] = useState<string | null>(null);
  const [dueDate, setDueDate] = useState("");
  const [goalId, setGoalId] = useState<string | null>(initialGoalId);
  const [lifeArea, setLifeArea] =
    useState<(typeof LIFE_AREAS)[number]>("personal");
  const [lifeAreaTouched, setLifeAreaTouched] = useState(false);
  // The repeat rule is an optional part of the draft; the shipped editor owns
  // its validation and end-mode handling.
  const [repeat, setRepeat] = useState<RecurrenceInput | null>(null);
  const [repeatOpen, setRepeatOpen] = useState(false);
  const [repeatDraft, setRepeatDraft] = useState<RecurrenceInput>(() =>
    defaultRecurrence(todayLocalIso()),
  );
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);
  // A create the route refused because the task looks like one that already
  // exists. The same draft is retried with `confirm_similar` once the user has
  // seen these.
  const [similarTasks, setSimilarTasks] = useState<SimilarTaskSummary[] | null>(
    null,
  );
  // The candidate the user picked failed to load; keep the panel as the
  // fallback rather than closing the draft silently.
  const [openTaskError, setOpenTaskError] = useState<string | null>(null);
  // A future-start rule creates no row today, so the create reports the first
  // occurrence date instead of closing as if a task appeared. A quota create
  // has no first occurrence at all — it reports the period's target instead.
  const [seriesCreated, setSeriesCreated] =
    useState<TaskSeriesCreatedResponse | null>(null);
  const [quotaCreated, setQuotaCreated] =
    useState<TaskQuotaCreatedResponse | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const { data: goalList = [] } = useGoals();
  const activeGoals = useMemo(
    () =>
      goalList.filter(
        (g) => g.status !== "completed" || g.id === initialGoalId,
      ),
    [goalList, initialGoalId],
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

  async function handleParse() {
    if (!text.trim()) return;
    setParsing(true);
    // A reparse is a different draft, so an earlier conflict no longer applies.
    setSimilarTasks(null);
    setOpenTaskError(null);
    setCreateError(null);
    try {
      const parsed = await parseTask(text);
      setPreview(parsed);
      setPriority(parsed.priority);
      setEstimate(parsed.estimated_minutes);
      setEffortLevel(parsed.effort_level);
      setEffortCategory(parsed.effort_category);
      setDueDate(parsed.due_date ?? "");
      // A pre-filled goal survives a parse that named none (the "Add
      // commitment" path); a goal the sentence names still wins.
      const parsedGoalId = parsed.goal_id ?? initialGoalId ?? null;
      setGoalId(parsedGoalId);
      setLifeArea(parsed.life_area ?? defaultLifeAreaForGoal(parsedGoalId));
      setLifeAreaTouched(false);
      if (parsed.scheduled_date) setScheduleDate(parsed.scheduled_date);
      if (parsed.scheduled_time) setScheduleTime(parsed.scheduled_time);
      // A schedule in the sentence becomes the repeat control's editable draft;
      // without one the row stays "Does not repeat", exactly as before.
      setRepeat(parsed.repeat ? parsedRepeatToInput(parsed.repeat) : null);
      setRepeatOpen(false);
    } finally {
      setParsing(false);
    }
  }

  const repeatStartDate = scheduleDate || todayLocalIso();

  function openRepeat() {
    setRepeatDraft(repeat ?? defaultRecurrence(repeatStartDate));
    setRepeatOpen(true);
  }

  function saveRepeat() {
    setRepeat(repeatDraft);
    setRepeatOpen(false);
  }

  function removeRepeat() {
    setRepeat(null);
    setRepeatOpen(false);
  }

  async function handleOpenTask(taskId: string) {
    if (!onOpenTask) return;
    setOpenTaskError(null);
    try {
      await onOpenTask(taskId);
    } catch {
      // The caller could not load the task; keep the draft and say so here.
      setOpenTaskError("Couldn't open that task. Try again.");
    }
  }

  async function handleConfirm() {
    if (!preview || creating) return;
    setCreating(true);
    setCreateError(null);
    setOpenTaskError(null);
    const payload: TaskCreate = {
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
      ...(repeat ? { repeat: taskRepeatPayload(repeat) } : {}),
    };
    // The user has seen the existing tasks and chose this one anyway.
    if (similarTasks) payload.confirm_similar = true;
    try {
      const created = await createTask(payload);
      if (isQuotaCreatedResponse(created)) {
        // A quota names no day: there is no first task to report, only the
        // period's target and what is still open in it.
        setQuotaCreated(created);
        return;
      }
      if (isSeriesCreatedResponse(created)) {
        // No row exists yet; report the schedule, then close like a create.
        setSeriesCreated(created);
        return;
      }
      onCreated();
    } catch (error) {
      const candidates = similarTasksFromError(error);
      if (candidates) {
        // The preview stays open: the draft is fine, the user just needs to
        // confirm it against these.
        setSimilarTasks(candidates);
      } else {
        setCreateError("Could not add the task. Try again.");
      }
    } finally {
      setCreating(false);
    }
  }

  const formatCategory = (v: string) => v.replace(/_/g, " ");

  return (
    <Modal
      open
      onClose={onClose}
      title="Add Task"
      size="md"
      initialFocusRef={inputRef}
    >
      <div className="space-y-4">
        {seriesCreated && (
          <div
            className="space-y-2 rounded-lg border border-border-subtle bg-bg-page p-4"
            data-testid="series-created"
          >
            <p className="text-sm font-medium text-text-primary">
              Repeat created
            </p>
            <p className="text-xs text-text-muted">
              The first task appears on{" "}
              <span data-testid="series-first-date">
                {formatFirstOccurrence(seriesCreated.first_occurrence_date)}
              </span>
              . Days after that follow the repeat.
            </p>
            <p className="text-label text-text-dim">
              ↻ {seriesCreated.repeat_label}
            </p>
            <Button onClick={onCreated}>Done</Button>
          </div>
        )}

        {quotaCreated && (
          <div
            className="space-y-2 rounded-lg border border-border-subtle bg-bg-page p-4"
            data-testid="quota-created"
          >
            <p className="text-sm font-medium text-text-primary">
              Repeat created
            </p>
            <p className="text-xs text-text-muted" data-testid="quota-landing">
              {quotaLandingLabel(quotaCreated.target_count)}
            </p>
            <p className="text-label text-text-dim">
              ↻{" "}
              {repeatDisplayLabel(
                quotaCreated.repeat,
                quotaCreated.repeat_label,
              )}
            </p>
            <Button onClick={onCreated}>Done</Button>
          </div>
        )}

        {!seriesCreated && !quotaCreated && (
          <div className="flex gap-2 items-stretch">
            <input
              ref={inputRef}
              value={text}
              onChange={(e) => {
                setText(e.target.value);
                if (preview) setPreview(null);
                setSimilarTasks(null);
                setOpenTaskError(null);
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !preview) handleParse();
                // Enter never confirms past a duplicate warning; the user must
                // press "Create anyway" deliberately.
                if (e.key === "Enter" && preview && !similarTasks)
                  handleConfirm();
              }}
              placeholder='Type naturally: "call amma tomorrow ~15m"'
              className="flex-1 border border-border-default rounded px-3 py-2 text-body-sm bg-bg-page focus:outline-none focus:border-border-focus"
            />
            {!preview && (
              <Button
                onClick={handleParse}
                disabled={!text.trim() || parsing}
                loading={parsing}
              >
                Parse
              </Button>
            )}
          </div>
        )}

        {!seriesCreated && !quotaCreated && preview && (
          <div className="bg-bg-page border border-border-subtle rounded-lg p-4 space-y-3">
            <p className="text-sm text-text-primary font-medium">
              {preview.title}
            </p>

            {preview.description && (
              <p className="text-xs text-text-muted">{preview.description}</p>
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
              <p className="text-label text-text-dim italic">
                {preview.ai_reasoning}
              </p>
            )}

            <div className="border-t border-border-subtle pt-3 space-y-2">
              <p className="text-tiny uppercase tracking-wider text-text-dim">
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

            <Button
              type="button"
              variant="ghost"
              size="sm"
              fullWidth
              aria-label="Repeat"
              onClick={openRepeat}
            >
              <span className="flex w-full items-center justify-between">
                <span className="text-micro uppercase tracking-label text-text-dim">
                  Repeat
                </span>
                <span className="text-text-primary">
                  {repeat ? `↻ ${cadenceLabel(repeat)}` : "Does not repeat"}
                </span>
              </span>
            </Button>

            {repeatOpen && (
              <RepeatEditor
                value={repeatDraft}
                startDate={repeatStartDate}
                onChange={setRepeatDraft}
                onSave={saveRepeat}
                onRemove={removeRepeat}
                onCancel={() => setRepeatOpen(false)}
              />
            )}

            {similarTasks && (
              <div
                role="status"
                data-testid="similar-tasks"
                className="space-y-2 rounded-lg border border-accent-gold bg-accent-gold-pale/20 p-3"
              >
                <p className="text-sm font-medium text-text-primary">
                  Looks like you already have this
                </p>
                <div className="space-y-1.5">
                  {similarTasks.map((task) => (
                    <div
                      key={task.id}
                      className="flex items-center gap-2 text-xs text-text-secondary"
                    >
                      <span className="min-w-0 flex-1 truncate">
                        #{task.reference_number} · {task.title} ·{" "}
                        {task.status.replace(/_/g, " ")}
                      </span>
                      {onOpenTask && (
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => void handleOpenTask(task.id)}
                        >
                          Open task
                        </Button>
                      )}
                    </div>
                  ))}
                </div>
                {openTaskError && (
                  <p role="alert" className="text-tiny text-accent-red">
                    {openTaskError}
                  </p>
                )}
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    // The user chose the task that already exists, so there is
                    // nothing left to add.
                    setSimilarTasks(null);
                    onClose();
                  }}
                >
                  Keep existing
                </Button>
              </div>
            )}

            {createError && (
              <p className="text-tiny text-accent-red">{createError}</p>
            )}

            <div className="flex gap-2 pt-1">
              <Button onClick={handleConfirm} disabled={creating}>
                {similarTasks
                  ? "Create anyway"
                  : scheduleDate
                    ? "Add & Schedule"
                    : "Add to Backlog"}
              </Button>
              <Button
                variant="ghost"
                onClick={() => {
                  setPreview(null);
                  setScheduleDate("");
                  setScheduleTime("");
                  setSimilarTasks(null);
                  setOpenTaskError(null);
                }}
              >
                Re-edit
              </Button>
            </div>
          </div>
        )}
      </div>
    </Modal>
  );
}
