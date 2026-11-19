/**
 * Coaching bell items (#179). The two coaching types are ordinary
 * `Suggestion` rows: the bell orders them ahead of everything else and labels
 * them in English, but the wire type strings stay the source of truth.
 */

export const COACHING_CHECK_BACK = "coaching_check_back";
export const COACHING_OFFER = "coaching_offer";
/** A Money question mirrored into the bell by the finance domain. */
export const FINANCE_REVIEW = "finance_review";
/** A Bill about to renew asks "Worth renewing?" (#521). */
export const FINANCE_RENEWAL = "finance_renewal";
/**
 * A card statement needs its password. The bell opens Money settings, never a
 * chat: a password must not be typed to the assistant.
 */
export const FINANCE_STATEMENT_PASSWORD = "finance_statement_password";
/** Where the bell sends the owner for a `FINANCE_STATEMENT_PASSWORD` item. */
export const STATEMENT_PASSWORD_LINK = "/money?settings=statements";

const COACHING_TYPES = new Set([COACHING_CHECK_BACK, COACHING_OFFER]);

/**
 * Bell order: check-back > offer > every other suggestion.
 * Notifications share the default rank, so they keep their usual newest-first
 * place after the coaching agenda.
 */
export const CHECK_BACK_RANK = 0;
export const OFFER_RANK = 1;
export const DEFAULT_RANK = 2;
/**
 * Renewal prompts sit above every Money question (the backend's
 * `finance_renewal.RENEWAL_RANK`); Money questions sit at the foot of the bell,
 * account questions ("Is HDFC Bank ••9556 yours?") before row questions — the
 * backend's `finance_review.bell_rank`.
 */
export const RENEWAL_RANK = 3;
export const MONEY_ACCOUNT_RANK = 4;
export const MONEY_ROW_RANK = 5;

const RANKS: Record<string, number> = {
  [COACHING_CHECK_BACK]: CHECK_BACK_RANK,
  [COACHING_OFFER]: OFFER_RANK,
};

export function isCoachingType(type: string | null | undefined): boolean {
  return type !== null && type !== undefined && COACHING_TYPES.has(type);
}

export function bellRank(type: string | null | undefined): number {
  if (!type) return DEFAULT_RANK;
  return RANKS[type] ?? DEFAULT_RANK;
}

/** The rank of one bell suggestion; a Money question ranks by its kind. */
export function suggestionBellRank(suggestion: {
  type: string;
  parsed_data: Record<string, unknown>;
}): number {
  if (suggestion.type === FINANCE_RENEWAL) return RENEWAL_RANK;
  if (suggestion.type === FINANCE_STATEMENT_PASSWORD) return MONEY_ACCOUNT_RANK;
  if (suggestion.type === FINANCE_REVIEW) {
    return suggestion.parsed_data["ref_type"] === "account"
      ? MONEY_ACCOUNT_RANK
      : MONEY_ROW_RANK;
  }
  return bellRank(suggestion.type);
}

/**
 * How many more Money questions wait on Money beyond the bell's own items (the
 * "N more on Money" line). Every Money item carries the same count.
 */
export function moneyQueueRemaining(
  suggestions: readonly {
    type: string;
    parsed_data: Record<string, unknown>;
  }[],
): number {
  const money = suggestions.find((s) => s.type === FINANCE_REVIEW);
  const value = money?.parsed_data["queue_remaining"];
  return typeof value === "number" && value > 0 ? value : 0;
}

/** Display label; non-coaching suggestions keep their raw type string. */
export function suggestionTypeLabel(type: string): string {
  switch (type) {
    case COACHING_CHECK_BACK:
      return "Check-back";
    case COACHING_OFFER:
      return "Plan offer";
    case FINANCE_REVIEW:
      return "Money";
    case FINANCE_RENEWAL:
      return "Renewal";
    case FINANCE_STATEMENT_PASSWORD:
      return "Statement password";
    default:
      return type;
  }
}

/** Provenance line for the card, or null when there is nothing honest to say. */
export function suggestionProvenance(
  type: string,
  inputSourceId: string | null,
): string | null {
  if (type === COACHING_CHECK_BACK) return "from your tasks";
  if (type === FINANCE_REVIEW) return "needs a look";
  if (type === FINANCE_RENEWAL) return "renews soon";
  if (type === FINANCE_STATEMENT_PASSWORD) return "opens in Money settings";
  if (inputSourceId) return "from journal";
  return null;
}

/** The approve button copy for a coaching review modal. */
export function coachingApproveLabel(type: string): string | null {
  switch (type) {
    case COACHING_OFFER:
      return "Talk it through";
    default:
      return null;
  }
}

/** Coaching review title; null means the generic suggestion modal. */
export function coachingReviewTitle(type: string): string | null {
  switch (type) {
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
