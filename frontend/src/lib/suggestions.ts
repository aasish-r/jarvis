import { normalizeRecurrence, repeatDisplayLabel } from "./recurrence";
import type { RecurrenceInput } from "../types/recurrence";

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function integerInRange(
  value: unknown,
  minimum: number,
  maximum: number,
): number | null {
  return typeof value === "number" &&
    Number.isInteger(value) &&
    value >= minimum &&
    value <= maximum
    ? value
    : null;
}

function nonEmptyString(value: unknown): string | null {
  return typeof value === "string" && value.length > 0 ? value : null;
}

/**
 * The repeat rule stored on `parsed_data.repeat`, normalized to the editor's
 * shape, or null when the payload is not a usable rule.
 *
 * The rule is untrusted JSON: the review Pane and the Assistant write it from
 * user input or a model proposal that may omit defaults (`{"freq": "daily"}` with
 * no `interval`/`weekdays`), and extraction leaves the field alone. The omissions
 * are filled here once, so no label or editor ever sees `NaN`/`undefined`, and
 * every repeat surface agrees on the same normalized rule.
 */
export function repeatRuleFromParsedData(
  parsedData: Record<string, unknown>,
): RecurrenceInput | null {
  const value = parsedData["repeat"];
  if (!isRecord(value)) return null;
  const isQuota = value["cadence"] === "quota";
  // A quota payload names no frequency (the cadence is its whole rule); the
  // editor's shape needs one, so it reads as the weekly default and the quota
  // branch below ignores it. A date-set rule must name a real frequency.
  const declaredFreq = value["freq"];
  const freq =
    declaredFreq === "daily" ||
    declaredFreq === "weekly" ||
    declaredFreq === "monthly"
      ? declaredFreq
      : isQuota
        ? "weekly"
        : null;
  if (freq === null) return null;

  const weekdays = Array.isArray(value["weekdays"])
    ? value["weekdays"].filter(
        (day): day is number =>
          typeof day === "number" &&
          Number.isInteger(day) &&
          day >= 0 &&
          day <= 6,
      )
    : [];
  const interval =
    typeof value["interval"] === "number" &&
    Number.isInteger(value["interval"]) &&
    value["interval"] >= 1
      ? value["interval"]
      : 1;

  return normalizeRecurrence({
    cadence: isQuota ? "quota" : undefined,
    period:
      isQuota && (value["period"] === "week" || value["period"] === "month")
        ? value["period"]
        : undefined,
    target_count: integerInRange(value["target_count"], 1, 31),
    freq,
    interval,
    weekdays: freq === "weekly" ? weekdays : [],
    month_day:
      freq === "monthly" ? integerInRange(value["month_day"], 1, 31) : null,
    until: nonEmptyString(value["until"]),
    count: integerInRange(value["count"], 1, Number.MAX_SAFE_INTEGER),
  });
}

/**
 * The human repeat label a suggestion's `parsed_data` carries, or null.
 *
 * The server echoes `parsed_data.repeat_label` when it has one and that wording
 * always wins; otherwise the stored rule is normalized (see
 * `repeatRuleFromParsedData`) and its cadence label derived locally, so a
 * chat-written `{"freq": "daily"}` reads "Every day" rather than a broken label,
 * and a malformed rule degrades to no line instead of throwing.
 */
export function suggestionRepeatLabel(
  parsedData: Record<string, unknown>,
): string | null {
  const serverLabel = parsedData["repeat_label"];
  if (typeof serverLabel === "string" && serverLabel.length > 0) {
    return serverLabel;
  }
  const rule = repeatRuleFromParsedData(parsedData);
  return rule ? repeatDisplayLabel(rule) : null;
}
