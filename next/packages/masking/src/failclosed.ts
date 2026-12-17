// Fail closed: scan the fully built request before it leaves. Any never-send hit throws.
// Only the detector type and a short SHA-256 of the value are ever logged.

import { type DetectorType, detect } from "./detectors.ts";
import { mapStrings } from "./session.ts";

export class PiiLeakError extends Error {
  constructor(readonly hits: { type: DetectorType; hash: string }[]) {
    super(`pii: never-send identifier in outgoing request (${hits.map((h) => `${h.type}#${h.hash}`).join(", ")})`);
    this.name = "PiiLeakError";
  }
}

export type Logger = (line: string) => void;

export async function shortHash(value: string): Promise<string> {
  const d = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value));
  return Array.from(new Uint8Array(d).slice(0, 6), (b) => b.toString(16).padStart(2, "0")).join("");
}

/**
 * Scans every decoded string value of the request (system, messages, tool results, tool
 * definitions) and the serialized body itself (catches anything assembled outside the JSON
 * walk). Throws PiiLeakError on any hit.
 */
export async function assertNoNeverSend(request: unknown, serialized: string, log: Logger = () => {}): Promise<void> {
  const found = new Map<string, DetectorType>();
  mapStrings(request, (s) => {
    for (const d of detect(s)) found.set(d.canonical, d.type);
    return s;
  });
  for (const d of detect(serialized)) found.set(d.canonical, d.type);
  if (found.size === 0) return;
  const hits = await Promise.all([...found].map(async ([v, type]) => ({ type, hash: await shortHash(v) })));
  for (const h of hits) log(`pii.blocked type=${h.type} hash=${h.hash}`);
  throw new PiiLeakError(hits);
}
