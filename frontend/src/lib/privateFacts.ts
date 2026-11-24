import { apiErrorOf } from "../api/errors";
import type { PrivateField } from "../types/memories";

/**
 * How to type each private fact (#543), shown where it is asked for: the bell's
 * unlock items and Settings → Memory → Replace. The value itself is never shown.
 * Dates are day first; the backend also takes ISO dates and month names.
 */
const FACT_HINTS: Partial<Record<PrivateField, string>> = {
  date_of_birth: "DD/MM/YYYY",
  pan: "ABCDE1234F", // pragma: allowlist secret
  mobile: "10 digits",
  card_last4: "4 digits",
};

export function factHint(field: PrivateField | undefined): string | undefined {
  return field ? FACT_HINTS[field] : undefined;
}

/**
 * What to say when saving a fact failed. A 400 is the backend refusing the value
 * (it names the field only), so say what shape it expects; anything else is a
 * save that didn't go through. Never echoes the value.
 */
export function factSaveError(
  error: unknown,
  field: PrivateField | null | undefined,
): string {
  if (apiErrorOf(error).status === 400) {
    const hint = factHint(field ?? undefined);
    return hint
      ? `Jarvis couldn't read that. Type it as ${hint}.`
      : "Jarvis couldn't read that. Check it and try again.";
  }
  return "That didn't save. Try again.";
}
