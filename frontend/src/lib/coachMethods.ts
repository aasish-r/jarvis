import type { CoachMethodKey } from "../types/settings";

/**
 * The five optional coaching strategies (#184) — a mirror of
 * `backend/app/domains/coaching/methods.py` for the Settings editor.
 *
 * The four core rules are not preferences. They are listed so the editor can
 * show what cannot be switched off, never as toggles.
 */
export interface CoachMethodSpec {
  key: CoachMethodKey;
  label: string;
  description: string;
}

export const COACH_METHODS: CoachMethodSpec[] = [
  {
    key: "anchor_if_then",
    label: "Anchor it",
    description:
      "Tie the behaviour to something that already happens: “after I pour coffee, I will…”.",
  },
  {
    key: "smallest_step",
    label: "Shrink the step",
    description:
      "When the plan was too big, ask for the smallest version that still counts.",
  },
  {
    key: "obstacle_contrast",
    label: "Name the obstacle",
    description:
      "Ask what the most likely obstacle looks like on a real day, before planning around it.",
  },
  {
    key: "coping_plan",
    label: "Plan for the bad day",
    description:
      "Decide in advance what still counts when the day goes wrong.",
  },
  {
    key: "fresh_start",
    label: "Start fresh",
    description:
      "After a gap, rebuild the anchor for how life looks now instead of resuming the old plan.",
  },
];

export const CORE_RULES: string[] = [
  "Ask, don't prescribe.",
  "Every outcome ends with a reason.",
  "Numbers are honest: planned and measured, never invented.",
  "No shame mechanics.",
];

export interface PushLevelSpec {
  value: number;
  label: string;
  description: string;
}

/** Mirrors `settings/push.py`; the names are the contract, not new copy. */
export const PUSH_LEVELS: PushLevelSpec[] = [
  {
    value: 1,
    label: "Witness",
    description: "never starts a conversation",
  },
  {
    value: 2,
    label: "Gentle",
    description: "the weekly reflection only",
  },
  {
    value: 3,
    label: "Balanced",
    description: "the reflection and the evening plan",
  },
  {
    value: 4,
    label: "Direct",
    description: "adds a goal nudge when one is slipping",
  },
  {
    value: 5,
    label: "Rigorous",
    description: "adds unprompted plan changes",
  },
];
