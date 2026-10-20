import type { CoachingReason } from "../types/coaching";

/**
 * The eight-reason taxonomy (#178), in the design record's order (§5.11).
 *
 * The labels are what the reason *sounds like* to the user, never the enum
 * name. The meaning and the intervention are shown only after a reason is
 * chosen, so the picker never reads as a judgement.
 */
export interface CoachingReasonSpec {
  reason: CoachingReason;
  label: string;
  meaning: string;
  nextStep: string;
}

export const COACHING_REASONS: CoachingReasonSpec[] = [
  {
    reason: "no-cue",
    label: "I forgot",
    meaning: "The prompt was missing; you knew what to do.",
    nextStep: "Add or move the anchor so it happens without remembering.",
  },
  {
    reason: "capacity",
    label: "Life got in the way",
    meaning: "You could do it, but not this week.",
    nextStep: "Shrink this week, or take a capacity week.",
  },
  {
    reason: "too-hard",
    label: "The step was too big",
    meaning: "The plan asked for more than the day allowed.",
    nextStep: "Make the step permanently smaller.",
  },
  {
    reason: "unclear",
    label: "I didn't know where to start",
    meaning: "The next action was never concrete enough to begin.",
    nextStep: "Name the first two minutes.",
  },
  {
    reason: "avoidance",
    label: "I didn't want to",
    meaning: "You could have, but it felt heavy.",
    nextStep: "Talk through what made it heavy. Dropping stays allowed.",
  },
  {
    reason: "no-longer-matters",
    label: "It doesn't matter any more",
    meaning: "The goal itself changed.",
    nextStep: "Drop it and name what replaces it.",
  },
  {
    reason: "context-changed",
    label: "Things changed",
    meaning: "Your days moved under the plan.",
    nextStep: "Rebuild the anchor for how life looks now.",
  },
  {
    reason: "replaced",
    label: "I did something else instead",
    meaning: "Something else already took its place.",
    nextStep: "Record the replacement; nothing to negotiate.",
  },
];

export function reasonSpec(reason: CoachingReason): CoachingReasonSpec {
  return (
    COACHING_REASONS.find((spec) => spec.reason === reason) ??
    COACHING_REASONS[0]
  );
}
