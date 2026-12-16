// Spike instrumentation only: the canary corpus, for counting (never printing) canaries.
import canaries from "../../../contracts/canaries.json" with { type: "json" };

function strings(v: unknown): string[] {
  if (typeof v === "string") return [v];
  if (Array.isArray(v)) return v.flatMap(strings);
  if (v && typeof v === "object") return Object.values(v).flatMap(strings);
  return [];
}

/** Every value that must never leave the device unmasked: never_send identifiers and third-party names. */
export const CANARIES: string[] = [...new Set([...strings(canaries.never_send), ...strings(canaries.pseudonymise)])];

/** How many distinct canaries occur in `text` (case-insensitive for names). */
export function countCanaries(text: string): number {
  const lower = text.toLowerCase();
  return CANARIES.filter((c) => lower.includes(c.toLowerCase())).length;
}
