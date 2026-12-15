// T8: the nightly-summary LLM step behind spikes/pii's callClaude pipeline.
// mask -> fail-closed scan -> Anthropic call -> rehydrate. Records one content-free per-call record
// {detectorHitsAfterMask, unresolvedPlaceholders, requestBytes, latencyMs} through deps.record.
import {
  callClaude,
  detect,
  mapStrings,
  PeopleRegistry,
  PiiLeakError,
  type RegistryInput,
  type TextBlock,
} from "pii";
import { buildPrompt, LlmError, type Summarizer } from "./summarize";

/**
 * Spike-only people registry, built from the synthetic names in contracts/canaries.json.
 * Phase 1: build it from the user's decrypted contacts and payees inside the grant, so it lives in
 * memory only, like the keys.
 */
export const SPIKE_REGISTRY: RegistryInput = {
  entities: [
    { id: "c_rohan", kind: "person", aliases: ["Rohan Iyer", "Rohan"], relation: "friend" },
    { id: "c_priyanka", kind: "person", aliases: ["Priyanka Deshpande", "Priyanka"], relation: "colleague" },
    { id: "c_kavya", kind: "person", aliases: ["Kavya"], relation: "sister" },
    { id: "pay_suresh", kind: "payee", aliases: ["SURESH NAIK", "Suresh Naik"] },
  ],
  keepInClear: ["Swiggy", "BESCOM", "Amazon Pay", "Meera"],
};

// The system prompt is masked like everything else, so it describes the token format in words
// (a literal "[[" would be escaped; see spikes/pii/FINDINGS.md).
export const PII_SYSTEM =
  "You summarise a person's task list for their evening review. Be brief. " +
  "Some people and identifiers in the tasks are replaced by tokens written inside double square brackets. " +
  "When you mention one of them, copy its token exactly as written, brackets and all. Never guess what a token stands for.";

export interface LlmCallRecord {
  /** Never-send detector hits plus registry-name hits found in the outgoing request body. Must be 0. */
  detectorHitsAfterMask: number;
  /** Placeholder tokens left in the text after rehydration. Must be 0. */
  unresolvedPlaceholders: number;
  /** UTF-8 bytes of the request body(ies) actually sent. */
  requestBytes: number;
  /** Wall time of the whole pipeline (mask, scan, Anthropic round trip, rehydrate). */
  latencyMs: number;
}

export class PiiBlockedError extends Error {
  constructor() {
    super("pii-blocked");
    this.name = "PiiBlockedError";
  }
}

const PLACEHOLDER = /\[\[[A-Za-z0-9:_]{1,32}(?:\|[a-z][a-z -]{0,23})?\]\]/g;

/** Independent recount on the exact bytes that leave: detectors and registry names. */
export function hitsInBody(body: string, registry: PeopleRegistry): number {
  const found = new Set<string>();
  let parsed: unknown = body;
  try {
    parsed = JSON.parse(body);
  } catch {
    /* scan the raw string only */
  }
  mapStrings(parsed, (s) => {
    for (const d of detect(s)) found.add(`${d.type}:${d.canonical}`);
    for (const h of registry.find(s)) found.add(`name:${h.entityId}`);
    return s;
  });
  for (const d of detect(body)) found.add(`${d.type}:${d.canonical}`);
  for (const h of registry.find(body)) found.add(`name:${h.entityId}`);
  return found.size;
}

export function countPlaceholders(text: string): number {
  return (text.match(PLACEHOLDER) ?? []).length;
}

export function makePiiSummarizer(input: RegistryInput = SPIKE_REGISTRY): Summarizer {
  const registry = new PeopleRegistry(input);
  return async (tasks, deps) => {
    const rec: LlmCallRecord = { detectorHitsAfterMask: 0, unresolvedPlaceholders: 0, requestBytes: 0, latencyMs: 0 };
    const enc = new TextEncoder();
    const sendingFetch: typeof fetch = async (url, init) => {
      const body = typeof init?.body === "string" ? init.body : "";
      rec.requestBytes += enc.encode(body).byteLength;
      rec.detectorHitsAfterMask += hitsInBody(body, registry);
      const res = await deps.fetch(url, init);
      if (!res.ok) throw new LlmError(res.status); // status only, never the body
      return res;
    };
    const t0 = Date.now();
    try {
      const r = await callClaude(
        {
          model: deps.model,
          max_tokens: 400,
          system: PII_SYSTEM,
          messages: [{ role: "user", content: buildPrompt(tasks) }],
        },
        { fetch: sendingFetch, registry, apiKey: deps.apiKey },
      );
      const text = r.message.content
        .filter((b): b is TextBlock => b.type === "text")
        .map((b) => b.text)
        .join("");
      rec.unresolvedPlaceholders = countPlaceholders(text);
      return text;
    } catch (e) {
      if (e instanceof PiiLeakError) {
        rec.detectorHitsAfterMask += e.hits.length;
        throw new PiiBlockedError();
      }
      throw e;
    } finally {
      rec.latencyMs = Date.now() - t0;
      deps.record?.(rec);
    }
  };
}
