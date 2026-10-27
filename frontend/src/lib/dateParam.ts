import { isValidIsoDate } from "./dates";

/** The URL param that carries the selected day. */
const DATE_PARAM = "date";

/**
 * How a page treats dates after today. The Planner and Journal let you browse
 * ahead; Fitness only has data up to today, so anything later is today.
 */
export type DateParamPolicy = "allow-future" | "clamp-to-today";

/**
 * The day a page shows, read from its URL: the `date` param when it is a real
 * calendar date the policy accepts, otherwise today. Reading never rewrites the
 * URL, so a hand-edited bad param is ignored rather than erased.
 */
export function parseDateParam(
  params: URLSearchParams,
  today: string,
  policy: DateParamPolicy,
): string {
  const raw = params.get(DATE_PARAM);
  if (!raw || !isValidIsoDate(raw)) return today;
  if (policy === "clamp-to-today" && raw > today) return today;
  return raw;
}

/**
 * A copy of `params` with the selected day written: today deletes the param
 * (the default day), any other day sets it. Every other param is preserved, so
 * unrelated URL state survives a date change. The caller adds its navigation
 * options.
 */
export function writeDateParam(
  params: URLSearchParams,
  selected: string,
  today: string,
): URLSearchParams {
  const next = new URLSearchParams(params);
  if (selected === today) next.delete(DATE_PARAM);
  else next.set(DATE_PARAM, selected);
  return next;
}
