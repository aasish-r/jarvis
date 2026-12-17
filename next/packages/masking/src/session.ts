// One PII session = one in-memory vault for one user's call (or tool loop).
// mask(): real text -> text with placeholders; rehydrate(): back again.

import { type DetectorType, detect, resolveOverlaps } from "./detectors.ts";
import type { PeopleRegistry } from "./registry.ts";

/** Detector types whose values are never restored (no vault entry is kept). */
export const DROP_TYPES: ReadonlySet<DetectorType> = new Set(["otp", "password"]);

const ESC = "⁠"; // WORD JOINER: "[[" in user text becomes "[⁠[".

// Complete placeholder: [[KEY]] or [[KEY|label]].
const COMPLETE = /^\[\[([A-Za-z0-9:_]{1,32})(?:\|([a-z][a-z -]{0,23}))?\]\]/;
// Any proper prefix of a placeholder (deliberately a little permissive: it only holds back).
const VIABLE = /^\[(?:\[[A-Za-z0-9:_]{0,32}(?:\|[a-z -]{0,24})?\]?)?$/;
const VIABLE_ESC = /^\[⁠?$/;
export const PLACEHOLDER_MAX = 64;

export interface OutputFlag {
  kind: "unknown_identifier" | "unknown_placeholder";
  type: string;
}

export class PiiSession {
  readonly registry: PeopleRegistry;
  /** placeholder key -> real value. Held only in memory. */
  private byKey = new Map<string, string>();
  /** entity id (or "doc:<type>:<canonical>") -> placeholder text */
  private byEntity = new Map<string, string>();
  private docCount = new Map<string, number>();
  private known = new Set<string>(); // canonical values the model was legitimately given
  readonly flags: OutputFlag[] = [];

  constructor(registry: PeopleRegistry) {
    this.registry = registry;
  }

  // ---- masking ---------------------------------------------------------------

  private entityPlaceholder(entityId: string): string {
    const cached = this.byEntity.get(entityId);
    if (cached) return cached;
    const e = this.registry.entities.get(entityId)!;
    const n = this.registry.index.get(entityId)!;
    const key = e.kind === "person" ? `P${n}` : `PAYEE${n}`;
    const label = e.relation && /^[a-z][a-z -]{0,23}$/.test(e.relation) ? `|${e.relation}` : "";
    const ph = `[[${key}${label}]]`;
    this.byEntity.set(entityId, ph);
    this.byKey.set(key, e.aliases[0]!);
    return ph;
  }

  private docPlaceholder(type: DetectorType, canonical: string): string {
    const id = `doc:${type}:${canonical}`;
    const cached = this.byEntity.get(id);
    if (cached) return cached;
    const n = (this.docCount.get(type) ?? 0) + 1;
    this.docCount.set(type, n);
    const key = n === 1 ? `DOC:${type}` : `DOC:${type}_${n}`;
    const ph = `[[${key}]]`;
    this.byEntity.set(id, ph);
    if (!DROP_TYPES.has(type)) {
      this.byKey.set(key, canonical);
      this.known.add(canonical);
    }
    return ph;
  }

  /** Mask one string of user data. */
  mask(text: string): string {
    type Span = { start: number; end: number; type: string; ph: () => string };
    const spans: Span[] = [
      ...detect(text).map((d) => ({
        start: d.start,
        end: d.end,
        type: d.type,
        ph: () => this.docPlaceholder(d.type, d.canonical),
      })),
      ...this.registry
        .find(text)
        .map((h) => ({ start: h.start, end: h.end, type: "name", ph: () => this.entityPlaceholder(h.entityId) })),
    ];
    // Never-send identifiers win over names (an email containing a name is still an email).
    const kept = resolveOverlaps(spans, (s) => (s.type === "name" ? 0 : 100));
    let out = "";
    let pos = 0;
    for (const s of kept) {
      out += escapeBrackets(text.slice(pos, s.start)) + s.ph();
      pos = s.end;
    }
    return out + escapeBrackets(text.slice(pos));
  }

  /** Mask every string inside a JSON-like value (keys left alone). */
  maskValue<T>(v: T): T {
    return mapStrings(v, (s) => this.mask(s)) as T;
  }

  // ---- rehydration -------------------------------------------------------------

  private restoreKey(key: string, raw: string): string {
    const v = this.byKey.get(key);
    if (v !== undefined) return v;
    const drop = /^DOC:([a-z_]+?)(?:_\d+)?$/.exec(key);
    if (drop && DROP_TYPES.has(drop[1] as DetectorType)) return `[redacted ${drop[1]}]`;
    this.flags.push({ kind: "unknown_placeholder", type: key.replace(/\d+$/, "") });
    return raw;
  }

  /**
   * Scan `buf`, replacing complete placeholders and escapes. When `final` is false,
   * stop at the first position that could still become a placeholder and return it as `rest`.
   * Rehydrating text in one go and in any chunking gives the same output, because a
   * decision at position j depends only on buf[j..j+PLACEHOLDER_MAX].
   */
  scan(buf: string, final: boolean, encode: (s: string) => string = (s) => s): { out: string; rest: string } {
    let out = "";
    let j = 0;
    while (j < buf.length) {
      const k = buf.indexOf("[", j);
      if (k < 0) {
        out += buf.slice(j);
        return { out, rest: "" };
      }
      out += buf.slice(j, k);
      const tail = buf.slice(k, k + PLACEHOLDER_MAX);
      if (buf[k + 1] === ESC && buf[k + 2] === "[") {
        out += "[";
        j = k + 2;
        continue;
      }
      const m = COMPLETE.exec(tail);
      if (m) {
        out += encode(this.restoreKey(m[1]!, m[0]));
        j = k + m[0].length;
        continue;
      }
      if (!final && (VIABLE.test(tail) || VIABLE_ESC.test(tail)) && k + tail.length === buf.length) {
        return { out, rest: buf.slice(k) };
      }
      out += "[";
      j = k + 1;
    }
    return { out, rest: "" };
  }

  rehydrate(text: string): string {
    return this.scan(text, true).out;
  }

  /** Resolve placeholders inside a tool_use input, value by value. */
  rehydrateValue<T>(v: T): T {
    return mapStrings(v, (s) => this.rehydrate(s)) as T;
  }

  /**
   * Output check on rehydrated model output: identifier-shaped values the model was never
   * given (hallucinated real-looking values). Only the type is recorded.
   */
  checkOutput(rehydrated: string): OutputFlag[] {
    const found: OutputFlag[] = [];
    for (const d of detect(rehydrated)) {
      if (!this.known.has(d.canonical)) found.push({ kind: "unknown_identifier", type: d.type });
    }
    this.flags.push(...found);
    return found;
  }
}

export function escapeBrackets(s: string): string {
  return s.replace(/\[(?=\[)/g, "[" + ESC);
}

export function mapStrings(v: unknown, f: (s: string) => string): unknown {
  if (typeof v === "string") return f(v);
  if (Array.isArray(v)) return v.map((x) => mapStrings(x, f));
  if (v && typeof v === "object") {
    const o: Record<string, unknown> = {};
    for (const [k, x] of Object.entries(v)) o[k] = mapStrings(x, f);
    return o;
  }
  return v;
}

/** Streaming rehydrator for SSE text_delta / input_json_delta. */
export class StreamRehydrator {
  private rest = "";
  constructor(
    private session: PiiSession,
    private encode: (s: string) => string = (s) => s,
  ) {}
  push(chunk: string): string {
    const { out, rest } = this.session.scan(this.rest + chunk, false, this.encode);
    this.rest = rest;
    return out;
  }
  flush(): string {
    const { out } = this.session.scan(this.rest, true, this.encode);
    this.rest = "";
    return out;
  }
}

/** For input_json_delta: a replacement lands inside a JSON string literal. */
export const jsonStringEncode = (s: string) => JSON.stringify(s).slice(1, -1);
