// The assistant's tool loop, run on the device. Same pipeline as spikes/pii callClaude (mask ->
// fail-closed scan -> fetch -> resolve tool args -> run tool locally -> re-mask result -> rehydrate),
// rebuilt from its exported pieces so each phase can be timed and the masked history kept across turns.
import {
  assertNoNeverSend,
  type ContentBlock,
  type Message,
  type MessageParam,
  maskToolResult,
  PeopleRegistry,
  PiiSession,
  type RegistryInput,
  type TextBlock,
  type ToolResultBlock,
  type ToolUseBlock,
} from "pii";
import type { ToolOutput } from "./cache.ts";
import { CATEGORIES, TASK_STATUSES } from "./schema.ts";

export const MODEL = "claude-haiku-5-5";

/** Spike registry, from the synthetic names in contracts/canaries.json. Phase 1: from decrypted contacts. */
export const REGISTRY: RegistryInput = {
  entities: [
    { id: "c_rohan", kind: "person", aliases: ["Rohan Iyer", "Rohan"], relation: "friend" },
    { id: "c_priyanka", kind: "person", aliases: ["Priyanka Deshpande", "Priyanka"], relation: "colleague" },
    { id: "c_kavya", kind: "person", aliases: ["Kavya"], relation: "sister" },
    { id: "pay_suresh", kind: "payee", aliases: ["SURESH NAIK", "Suresh Naik"] },
  ],
  keepInClear: ["Swiggy", "BESCOM", "Amazon Pay", "Meera"],
};

const date = { type: "string", description: "YYYY-MM-DD, inclusive" };
export const TOOLS = [
  {
    name: "spending",
    description: "Net spending (refunds subtract) in Indian rupees for one category, or all, over a date range.",
    input_schema: {
      type: "object",
      properties: { category: { type: "string", enum: [...CATEGORIES, "all"] }, from: date, to: date },
      required: ["category", "from", "to"],
    },
  },
  {
    name: "focus_sessions",
    description: "Focus sessions over a date range: count, total minutes, hours, and the biggest blocks by title.",
    input_schema: { type: "object", properties: { from: date, to: date }, required: ["from", "to"] },
  },
  {
    name: "tasks",
    description: "Tasks with a status: the total and the next ones by due date.",
    input_schema: {
      type: "object",
      properties: { status: { type: "string", enum: [...TASK_STATUSES] }, limit: { type: "integer", minimum: 1, maximum: 50 } },
      required: ["status"],
    },
  },
];

export const systemPrompt = (today: string) =>
  `You are Jarvis, a personal assistant running on the user's phone. Today is ${today}. ` +
  "Answer questions about their spending, focus time and tasks with the tools. Amounts are Indian rupees. " +
  "Some people and identifiers are replaced by tokens written inside double square brackets. " +
  "When you mention one, copy its token exactly as written, brackets and all. Never guess what a token stands for.";

export interface TurnTimings {
  /** Masking user text + tool results (PII layer). */
  maskMs: number;
  /** Fail-closed detector scan of each outgoing body. */
  scanMs: number;
  /** Tool execution as seen from the page (worker RPC, query, decrypt, compute). */
  toolMs: number;
  /** Of which WebCrypto (unwrap + decrypt) inside the worker. */
  decryptMs: number;
  /** Of which SQLite inside the worker. */
  queryMs: number;
  /** Network / model time (fetch to parsed JSON). */
  llmMs: number;
  rehydrateMs: number;
  totalMs: number;
  /** totalMs - llmMs: what the device itself costs per turn. */
  deviceMs: number;
  rounds: number;
  requestBytes: number;
  rowsTouched: number;
  decrypts: number;
  unwraps: number;
}

export interface TurnDeps {
  /** The network: the proxy, or an in-app mock. */
  fetch: typeof fetch;
  url: string;
  headers?: Record<string, string>;
  runTool: (name: string, input: unknown) => Promise<ToolOutput>;
  /** Spike instrumentation: sees each plaintext tool output and the masked string sent instead. */
  inspect?: (plain: unknown, masked: string) => void;
}

export class Conversation {
  readonly session: PiiSession;
  /** Masked history, exactly as sent. */
  private working: MessageParam[] = [];
  private system: string;

  constructor(
    today: string,
    registry: RegistryInput = REGISTRY,
  ) {
    this.session = new PiiSession(new PeopleRegistry(registry));
    this.system = this.session.mask(systemPrompt(today));
  }

  async turn(userText: string, deps: TurnDeps): Promise<{ text: string; timings: TurnTimings }> {
    const s = this.session;
    const t: TurnTimings = {
      maskMs: 0, scanMs: 0, toolMs: 0, decryptMs: 0, queryMs: 0, llmMs: 0, rehydrateMs: 0, totalMs: 0, deviceMs: 0,
      rounds: 0, requestBytes: 0, rowsTouched: 0, decrypts: 0, unwraps: 0,
    };
    const t0 = performance.now();
    let m = performance.now();
    this.working.push({ role: "user", content: s.mask(userText) });
    t.maskMs += performance.now() - m;

    for (;;) {
      t.rounds++;
      const req = { model: MODEL, max_tokens: 1024, system: this.system, tools: TOOLS, messages: this.working };
      const body = JSON.stringify(req);
      t.requestBytes += new TextEncoder().encode(body).byteLength;
      m = performance.now();
      await assertNoNeverSend(req, body);
      t.scanMs += performance.now() - m;

      m = performance.now();
      const res = await deps.fetch(deps.url, {
        method: "POST",
        headers: { "content-type": "application/json", "anthropic-version": "2023-06-01", ...deps.headers },
        body,
      });
      if (!res.ok) throw new Error(`llm-http-${res.status}`); // status only
      const raw = (await res.json()) as Message;
      t.llmMs += performance.now() - m;

      const uses = raw.content.filter((b): b is ToolUseBlock => b.type === "tool_use");
      if (raw.stop_reason === "tool_use" && uses.length && t.rounds < 6) {
        const results: ToolResultBlock[] = [];
        for (const tu of uses) {
          m = performance.now();
          const input = s.rehydrateValue(tu.input);
          t.rehydrateMs += performance.now() - m;
          try {
            m = performance.now();
            const out = await deps.runTool(tu.name, input);
            t.toolMs += performance.now() - m;
            t.decryptMs += out.stats.cryptoMs;
            t.queryMs += out.stats.queryMs;
            t.rowsTouched += out.stats.rows;
            t.decrypts += out.stats.decrypts;
            t.unwraps += out.stats.unwraps;
            m = performance.now();
            const masked = maskToolResult(s, out.result);
            t.maskMs += performance.now() - m;
            deps.inspect?.(out.result, masked);
            results.push({ type: "tool_result", tool_use_id: tu.id, content: masked });
          } catch {
            results.push({ type: "tool_result", tool_use_id: tu.id, content: "tool failed", is_error: true });
          }
        }
        this.working.push({ role: "assistant", content: raw.content }, { role: "user", content: results });
        continue;
      }

      this.working.push({ role: "assistant", content: raw.content });
      m = performance.now();
      const text = raw.content
        .filter((b: ContentBlock): b is TextBlock => b.type === "text")
        .map((b) => s.rehydrate(b.text))
        .join("");
      s.checkOutput(text);
      t.rehydrateMs += performance.now() - m;
      t.totalMs = performance.now() - t0;
      t.deviceMs = t.totalMs - t.llmMs;
      return { text, timings: t };
    }
  }
}
