import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import type { DispositionInput } from "../api/coaching";
import { useDisposition } from "../hooks/useCoaching";
import { COACHING_REASONS } from "../lib/coachingReasons";
import { addDays } from "../lib/dates";
import { applyEffects } from "../lib/effects";
import {
  addMinutesToWallClock,
  localDate,
  localTime,
  resolutionKind,
  resolutionMinutes,
  resolutionTimeRange,
  targetDay,
  type ResolutionTarget,
} from "../lib/resolution";
import type { CoachingReason } from "../types/coaching";
import {
  Banner,
  Button,
  Field,
  Input,
  Modal,
  OptionRow,
  SectionLabel,
  Text,
  Textarea,
} from "../ui";

interface Props {
  target: ResolutionTarget;
  onClose(): void;
  /** Done on a focus block continues into the existing focus check-in. */
  onDoneFocus?(target: ResolutionTarget): void;
  onResolved?(message?: string): void;
}

type Step = "outcome" | "move" | "dropped";
type Choice = "done" | "move" | "dropped";
type MoveOption = "tomorrow" | "backlog" | "pick";
type MoveScope = "this" | "following" | "all";

const SCOPE_OPTIONS: Array<{ scope: MoveScope; label: string }> = [
  { scope: "this", label: "This slot" },
  { scope: "following", label: "This and following" },
  { scope: "all", label: "All slots" },
];

const OUTCOME_OPTIONS: Array<{
  choice: Choice;
  label: string;
  helper: string;
}> = [
  { choice: "done", label: "Done", helper: "It happened." },
  {
    choice: "move",
    label: "Move",
    helper: "Pick a new time. It stays in the plan.",
  },
  {
    choice: "dropped",
    label: "Dropped",
    helper: "Let it go. Pick one of the eight reasons.",
  },
];

/** The day a move lands on, so both days can be invalidated. */
function destinationDay(
  destination: DispositionInput["destination"],
): string | null {
  if (!destination) return null;
  return localDate(destination.starts_at) ?? destination.scheduled_date ?? null;
}

function serverDetail(error: unknown): string {
  const detail = (
    error as { response?: { data?: { detail?: unknown } } } | undefined
  )?.response?.data?.detail;
  if (typeof detail === "string" && detail.trim()) return detail;
  return "Couldn't save that. Try again.";
}

/**
 * The moment-of-truth sheet (#208): one modal that resolves one ended item —
 * `Done | Move | Dropped` — and writes the user's statement, never a guess.
 *
 * A move carries a destination (that is the whole point of #207) and an
 * optional reason; a drop carries a required one. Nothing is written until the
 * server accepts it; closing writes nothing.
 */
export function ResolutionSheet({
  target,
  onClose,
  onDoneFocus,
  onResolved,
}: Props) {
  const disposition = useDisposition();
  const queryClient = useQueryClient();
  const [step, setStep] = useState<Step>("outcome");
  const [choice, setChoice] = useState<Choice | null>(null);
  const [moveOption, setMoveOption] = useState<MoveOption | null>(null);
  const [pickDate, setPickDate] = useState("");
  const [pickTime, setPickTime] = useState(
    localTime(target.startsAt) ?? target.scheduledTime ?? "",
  );
  const [scope, setScope] = useState<MoveScope>("this");
  const [reason, setReason] = useState<CoachingReason | null>(null);
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);

  const sourceDay = targetDay(target);
  const minutes = resolutionMinutes(target);
  const range = resolutionTimeRange(target);
  const isTask = target.refType === "task";
  // A bare block has no linked tasks and the planner cancels it, not the
  // backlog: the backend only accepts `backlog` for a task destination.
  const offersBacklog = isTask;
  const pending = disposition.isPending;

  function buildDestination(): DispositionInput["destination"] | null {
    if (!moveOption) return null;
    if (moveOption === "backlog") {
      return isTask ? { backlog: true } : null;
    }
    if (moveOption === "tomorrow") {
      if (isTask) {
        return {
          scheduled_date: addDays(sourceDay, 1),
          scheduled_time: target.scheduledTime ?? null,
          backlog: false,
        };
      }
      const startTime = localTime(target.startsAt);
      if (!startTime) return null;
      const startsAt = `${addDays(sourceDay, 1)}T${startTime}:00`;
      return {
        starts_at: startsAt,
        ends_at: addMinutesToWallClock(startsAt, minutes),
        scope,
      };
    }
    if (!pickDate || !pickTime) return null;
    if (isTask) {
      return {
        scheduled_date: pickDate,
        scheduled_time: pickTime,
        backlog: false,
      };
    }
    const startsAt = `${pickDate}T${pickTime}:00`;
    return {
      starts_at: startsAt,
      ends_at: addMinutesToWallClock(startsAt, minutes),
      scope,
    };
  }

  const destination = step === "move" ? buildDestination() : null;
  const canSubmitMove = destination !== null;
  const canSubmitDrop = reason !== null;

  async function submit(input: DispositionInput): Promise<boolean> {
    setError(null);
    const effects = [`dayPlan:${sourceDay}`];
    const landing = destinationDay(input.destination);
    if (landing && landing !== sourceDay) effects.push(`dayPlan:${landing}`);
    if (target.refType === "task") effects.push("tasks");
    try {
      await disposition.mutateAsync(input);
      await applyEffects(queryClient, effects);
      return true;
    } catch (writeError) {
      setError(serverDetail(writeError));
      return false;
    }
  }

  async function handleDone() {
    const ok = await submit({
      ref_type: target.refType,
      ref_id: target.refId,
      outcome: "done",
      day: sourceDay,
    });
    if (!ok) return;
    if (target.focusBlock) {
      onDoneFocus?.(target);
      onResolved?.("Done. The check-in is optional.");
    } else {
      onResolved?.("Marked done.");
    }
    onClose();
  }

  async function handleMove() {
    const next = buildDestination();
    if (!next) return;
    const ok = await submit({
      ref_type: target.refType,
      ref_id: target.refId,
      outcome: "moved",
      destination: next,
      reason: reason ?? undefined,
      note: note.trim() || undefined,
      day: sourceDay,
    });
    if (!ok) return;
    onResolved?.("Moved.");
    onClose();
  }

  async function handleDrop() {
    if (!reason) return;
    const ok = await submit({
      ref_type: target.refType,
      ref_id: target.refId,
      outcome: "dropped",
      reason,
      note: note.trim() || undefined,
      day: sourceDay,
    });
    if (!ok) return;
    onResolved?.("Dropped.");
    onClose();
  }

  function handleContinue() {
    if (!choice) return;
    if (choice === "done") {
      void handleDone();
      return;
    }
    setError(null);
    setStep(choice === "move" ? "move" : "dropped");
  }

  const title =
    step === "move"
      ? "Where to move it?"
      : step === "dropped"
        ? "Why is it dropped?"
        : target.title;

  return (
    <Modal
      open
      onClose={onClose}
      size="md"
      eyebrow="Post-session"
      title={title}
      footer={
        step === "outcome" ? (
          <>
            <Button variant="ghost" onClick={onClose} disabled={pending}>
              Dismiss for now
            </Button>
            <Button
              variant="gold"
              onClick={handleContinue}
              disabled={!choice}
              loading={pending}
            >
              Continue
            </Button>
          </>
        ) : step === "move" ? (
          <>
            <Button
              variant="ghost"
              onClick={() => setStep("outcome")}
              disabled={pending}
            >
              Cancel
            </Button>
            <Button
              variant="gold"
              onClick={() => void handleMove()}
              disabled={!canSubmitMove || pending}
              loading={pending}
            >
              Move it
            </Button>
          </>
        ) : (
          <>
            <Button
              variant="ghost"
              onClick={() => setStep("outcome")}
              disabled={pending}
            >
              Cancel
            </Button>
            <Button
              variant="gold"
              onClick={() => void handleDrop()}
              disabled={!canSubmitDrop || pending}
              loading={pending}
            >
              Save
            </Button>
          </>
        )
      }
    >
      {step === "outcome" && (
        <>
          <Text as="p" variant="muted">
            {`${minutes} min · ${resolutionKind(target)}`}
          </Text>
          {range ? (
            <Text as="p" variant="label" className="mt-0.5">
              {range}
            </Text>
          ) : null}
          <SectionLabel className="mt-4 mb-2">What happened?</SectionLabel>
          <div role="radiogroup" aria-label="Outcome" className="space-y-1">
            {OUTCOME_OPTIONS.map((option) => {
              const active = choice === option.choice;
              return (
                <OptionRow
                  key={option.choice}
                  role="radio"
                  aria-checked={active}
                  selected={active}
                  onClick={() => {
                    setChoice(option.choice);
                    setError(null);
                  }}
                >
                  <Text as="span" variant="body-strong">
                    {option.label}
                  </Text>
                  <Text as="span" variant="muted">
                    {option.helper}
                  </Text>
                </OptionRow>
              );
            })}
          </div>
          <Text as="p" variant="dim" className="mt-3">
            Dismissing writes nothing. The item stays unresolved.
          </Text>
        </>
      )}

      {step === "move" && (
        <>
          <Text as="p" variant="muted">
            {`Currently ${range ?? `${sourceDay} · ${target.title}`}`}
          </Text>
          <SectionLabel className="mt-4 mb-2">Move to…</SectionLabel>
          <div role="radiogroup" aria-label="Destination" className="space-y-1">
            <OptionRow
              role="radio"
              aria-checked={moveOption === "tomorrow"}
              selected={moveOption === "tomorrow"}
              onClick={() => {
                setMoveOption("tomorrow");
                setError(null);
              }}
            >
              <Text as="span" variant="body-strong">
                Tomorrow at the same time
              </Text>
              <Text as="span" variant="muted">
                {`${localTime(target.startsAt) ?? target.scheduledTime ?? "Same time"} · same duration`}
              </Text>
            </OptionRow>
            {offersBacklog && (
              <OptionRow
                role="radio"
                aria-checked={moveOption === "backlog"}
                selected={moveOption === "backlog"}
                onClick={() => {
                  setMoveOption("backlog");
                  setError(null);
                }}
              >
                <Text as="span" variant="body-strong">
                  Backlog
                </Text>
                <Text as="span" variant="muted">
                  No date; it leaves the day plan.
                </Text>
              </OptionRow>
            )}
            <OptionRow
              role="radio"
              aria-checked={moveOption === "pick"}
              selected={moveOption === "pick"}
              onClick={() => {
                setMoveOption("pick");
                setError(null);
              }}
            >
              <Text as="span" variant="body-strong">
                Pick a date and time
              </Text>
              <Text as="span" variant="muted">
                Open the picker.
              </Text>
            </OptionRow>
          </div>

          {moveOption === "pick" && (
            <div className="mt-3 grid gap-2 sm:grid-cols-2">
              <Field label="Date" htmlFor="resolution-move-date">
                <Input
                  id="resolution-move-date"
                  type="date"
                  value={pickDate}
                  onChange={(event) => setPickDate(event.target.value)}
                />
              </Field>
              <Field label="Time" htmlFor="resolution-move-time">
                <Input
                  id="resolution-move-time"
                  type="time"
                  value={pickTime}
                  onChange={(event) => setPickTime(event.target.value)}
                />
              </Field>
            </div>
          )}

          {target.recurring && (
            <div className="mt-3">
              <SectionLabel as="div" className="mb-2">
                Repeats
              </SectionLabel>
              <div className="flex flex-wrap gap-2">
                {SCOPE_OPTIONS.map((option) => (
                  <Button
                    key={option.scope}
                    size="sm"
                    variant={scope === option.scope ? "gold-outline" : "ghost"}
                    aria-pressed={scope === option.scope}
                    onClick={() => setScope(option.scope)}
                  >
                    {option.label}
                  </Button>
                ))}
              </div>
            </div>
          )}

          <div className="mt-4">
            <SectionLabel as="div" className="mb-1">
              Why? (optional)
            </SectionLabel>
            <Text as="p" variant="dim">
              One of the eight, only if you want the coach to remember it. The
              move is complete without it.
            </Text>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {COACHING_REASONS.map((spec) => (
                <Button
                  key={spec.reason}
                  size="sm"
                  variant={reason === spec.reason ? "gold-outline" : "ghost"}
                  aria-pressed={reason === spec.reason}
                  onClick={() =>
                    setReason(reason === spec.reason ? null : spec.reason)
                  }
                >
                  {spec.label}
                </Button>
              ))}
            </div>
          </div>

          <Field label="Note (optional)" htmlFor="resolution-move-note">
            <Textarea
              id="resolution-move-note"
              rows={2}
              className="mt-1"
              value={note}
              onChange={(event) => setNote(event.target.value)}
            />
          </Field>

          {!canSubmitMove && (
            <Text as="p" variant="dim" className="mt-2">
              Pick a destination to move it. Nothing is saved until you do.
            </Text>
          )}
        </>
      )}

      {step === "dropped" && (
        <>
          <Text as="p" variant="muted">
            {`${minutes} min · ${resolutionKind(target)}`}
          </Text>
          <SectionLabel className="mt-4 mb-2">Why is it dropped?</SectionLabel>
          <div role="radiogroup" aria-label="Reason" className="space-y-1">
            {COACHING_REASONS.map((spec) => {
              const active = reason === spec.reason;
              return (
                <OptionRow
                  key={spec.reason}
                  role="radio"
                  aria-checked={active}
                  selected={active}
                  onClick={() => {
                    setReason(spec.reason);
                    setError(null);
                  }}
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
          <Field
            label="Anything else? (optional)"
            htmlFor="resolution-drop-note"
          >
            <Textarea
              id="resolution-drop-note"
              rows={2}
              className="mt-1"
              value={note}
              onChange={(event) => setNote(event.target.value)}
            />
          </Field>
          {!canSubmitDrop && (
            <Text as="p" variant="dim" className="mt-2">
              A dropped item needs one of the eight reasons.
            </Text>
          )}
        </>
      )}

      {error && (
        <Banner tone="danger" className="mt-4">
          <Text as="p" variant="body">
            {error}
          </Text>
        </Banner>
      )}
    </Modal>
  );
}
