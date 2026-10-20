/**
 * Coaching bell items (#179). The three coaching types are ordinary
 * `Suggestion` rows: the bell orders them ahead of everything else and labels
 * them in English, but the wire type strings stay the source of truth.
 */

export const COACHING_CHECK_BACK = "coaching_check_back";
export const COACHING_CANDIDATE = "coaching_candidate";
export const COACHING_OFFER = "coaching_offer";

const COACHING_TYPES = new Set([
  COACHING_CHECK_BACK,
  COACHING_CANDIDATE,
  COACHING_OFFER,
]);

/**
 * Bell order: check-back > candidate > offer > every other suggestion.
 * Notifications share the default rank, so they keep their usual newest-first
 * place after the coaching agenda.
 */
export const CHECK_BACK_RANK = 0;
export const CANDIDATE_RANK = 1;
export const OFFER_RANK = 2;
export const DEFAULT_RANK = 3;

const RANKS: Record<string, number> = {
  [COACHING_CHECK_BACK]: CHECK_BACK_RANK,
  [COACHING_CANDIDATE]: CANDIDATE_RANK,
  [COACHING_OFFER]: OFFER_RANK,
};

export function isCoachingType(type: string | null | undefined): boolean {
  return type !== null && type !== undefined && COACHING_TYPES.has(type);
}

export function bellRank(type: string | null | undefined): number {
  if (!type) return DEFAULT_RANK;
  return RANKS[type] ?? DEFAULT_RANK;
}

/** Display label; non-coaching suggestions keep their raw type string. */
export function suggestionTypeLabel(type: string): string {
  switch (type) {
    case COACHING_CHECK_BACK:
      return "Check-back";
    case COACHING_CANDIDATE:
      return "Candidate";
    case COACHING_OFFER:
      return "Plan offer";
    default:
      return type;
  }
}

/** Provenance line for the card, or null when there is nothing honest to say. */
export function suggestionProvenance(
  type: string,
  inputSourceId: string | null,
): string | null {
  if (type === COACHING_CHECK_BACK) return "from a promise";
  if (inputSourceId) return "from journal";
  return null;
}

/** The approve button copy for a coaching review modal. */
export function coachingApproveLabel(type: string): string | null {
  switch (type) {
    case COACHING_CANDIDATE:
      return "Make it a promise";
    case COACHING_OFFER:
      return "Talk it through";
    default:
      return null;
  }
}

/** Coaching review title; null means the generic suggestion modal. */
export function coachingReviewTitle(type: string): string | null {
  switch (type) {
    case COACHING_CANDIDATE:
      return "Did you mean this as a promise?";
    case COACHING_OFFER:
      return "Talk this through?";
    default:
      return null;
  }
}

/** Dismiss copy: a coaching "no" is "not now", never a silent drop. */
export function coachingDismissLabel(type: string): string | null {
  return isCoachingType(type) ? "Not now" : null;
}
