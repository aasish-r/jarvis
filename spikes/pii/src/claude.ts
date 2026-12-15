// callClaude: the whole PII pipeline around the Anthropic Messages API.
// mask -> fail-closed scan -> fetch (injectable) -> [tool loop: resolve args, run tool, re-mask result]
// -> rehydrate (streamed or not) -> output check.

import { assertNoNeverSend, type Logger } from "./failclosed.ts";
import { PeopleRegistry, type RegistryInput } from "./registry.ts";
import { PiiSession, StreamRehydrator, jsonStringEncode, type OutputFlag } from "./session.ts";

// ---- minimal Messages API shapes --------------------------------------------------

export type TextBlock = { type: "text"; text: string };
export type ToolUseBlock = { type: "tool_use"; id: string; name: string; input: unknown };
export type ToolResultBlock = {
  type: "tool_result";
  tool_use_id: string;
  content?: string | TextBlock[];
  is_error?: boolean;
};
export type ContentBlock = TextBlock | ToolUseBlock | ToolResultBlock | { type: string; [k: string]: unknown };
export interface MessageParam {
  role: "user" | "assistant";
  content: string | ContentBlock[];
}
export interface MessagesRequest {
  model: string;
  max_tokens: number;
  system?: string | TextBlock[];
  messages: MessageParam[];
  tools?: unknown[];
  stream?: boolean;
  [k: string]: unknown;
}
export interface Message {
  id: string;
  type: "message";
  role: "assistant";
  model: string;
  content: ContentBlock[];
  stop_reason: string | null;
  usage?: unknown;
}

export type ToolFn = (input: any) => unknown | Promise<unknown>;

export interface CallOptions {
  fetch: typeof fetch;
  registry: PeopleRegistry | RegistryInput;
  tools?: Record<string, ToolFn>;
  apiKey?: string;
  url?: string;
  log?: Logger;
  /** Rehydrated text as it streams (request.stream = true). */
  onText?: (text: string) => void;
  maxToolRounds?: number;
}

export interface CallResult {
  /** Final assistant message with real values restored. */
  message: Message;
  /** Output-check flags (types only). */
  flags: OutputFlag[];
  /** Number of HTTP calls made. */
  rounds: number;
}

// ---- masking request parts --------------------------------------------------------

function maskBlock(s: PiiSession, b: ContentBlock): ContentBlock {
  switch (b.type) {
    case "text":
      return { ...b, text: s.mask((b as TextBlock).text) };
    case "tool_use":
      return { ...b, input: s.maskValue((b as ToolUseBlock).input) };
    case "tool_result": {
      const r = b as ToolResultBlock;
      return { ...r, content: typeof r.content === "string" ? s.mask(r.content) : r.content?.map((x) => maskBlock(s, x) as TextBlock) };
    }
    default:
      return s.maskValue(b);
  }
}

export function maskRequest(s: PiiSession, req: MessagesRequest): MessagesRequest {
  return {
    ...req,
    system: typeof req.system === "string" ? s.mask(req.system) : req.system?.map((b) => maskBlock(s, b) as TextBlock),
    messages: req.messages.map((m) => ({
      role: m.role,
      content: typeof m.content === "string" ? s.mask(m.content) : m.content.map((b) => maskBlock(s, b)),
    })),
  };
}

/** Real tool output -> masked tool_result content. */
export function maskToolResult(s: PiiSession, output: unknown): string {
  return typeof output === "string" ? s.mask(output) : JSON.stringify(s.maskValue(output));
}

function rehydrateMessage(s: PiiSession, m: Message): Message {
  return {
    ...m,
    content: m.content.map((b) =>
      b.type === "text"
        ? { ...b, text: s.rehydrate((b as TextBlock).text) }
        : b.type === "tool_use"
          ? { ...b, input: s.rehydrateValue((b as ToolUseBlock).input) }
          : b,
    ),
  };
}

// ---- SSE ------------------------------------------------------------------------

async function* sseEvents(body: ReadableStream<Uint8Array>): AsyncGenerator<any> {
  const reader = body.getReader();
  const dec = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    buf += done ? dec.decode() : dec.decode(value, { stream: true });
    buf = buf.replace(/\r\n/g, "\n");
    let i: number;
    while ((i = buf.indexOf("\n\n")) >= 0) {
      const raw = buf.slice(0, i);
      buf = buf.slice(i + 2);
      const data = raw
        .split("\n")
        .filter((l) => l.startsWith("data:"))
        .map((l) => l.slice(5).trimStart())
        .join("\n");
      if (data) yield JSON.parse(data);
    }
    if (done) return;
  }
}

/**
 * Reads a streamed reply. Returns the raw (still masked) message; emits rehydrated text
 * through onText as it arrives. tool_use input is buffered whole and parsed only at
 * content_block_stop, never acted on while partial.
 */
export async function readStream(
  body: ReadableStream<Uint8Array>,
  s: PiiSession,
  onText?: (t: string) => void,
  onInputJson?: (index: number, partialRehydrated: string) => void,
): Promise<Message> {
  let msg: Message | undefined;
  const blocks: ContentBlock[] = [];
  const partial = new Map<number, string>();
  const rehyd = new Map<number, StreamRehydrator>();
  for await (const ev of sseEvents(body)) {
    switch (ev.type) {
      case "message_start":
        msg = { ...ev.message, content: [] };
        break;
      case "content_block_start": {
        const b = { ...ev.content_block };
        if (b.type === "text") {
          b.text = "";
          rehyd.set(ev.index, new StreamRehydrator(s));
        }
        if (b.type === "tool_use") {
          partial.set(ev.index, "");
          rehyd.set(ev.index, new StreamRehydrator(s, jsonStringEncode));
        }
        blocks[ev.index] = b;
        break;
      }
      case "content_block_delta": {
        const b = blocks[ev.index] as any;
        const r = rehyd.get(ev.index);
        if (ev.delta.type === "text_delta") {
          b.text += ev.delta.text;
          const out = r!.push(ev.delta.text);
          if (out) onText?.(out);
        } else if (ev.delta.type === "input_json_delta") {
          partial.set(ev.index, partial.get(ev.index)! + ev.delta.partial_json);
          const out = r!.push(ev.delta.partial_json);
          if (out) onInputJson?.(ev.index, out);
        }
        break;
      }
      case "content_block_stop": {
        const b = blocks[ev.index] as any;
        const r = rehyd.get(ev.index);
        const out = r?.flush();
        if (b.type === "text" && out) onText?.(out);
        if (b.type === "tool_use") {
          if (out) onInputJson?.(ev.index, out);
          const json = partial.get(ev.index)!;
          b.input = json ? JSON.parse(json) : {};
        }
        break;
      }
      case "message_delta":
        if (msg) {
          msg.stop_reason = ev.delta?.stop_reason ?? msg.stop_reason;
          msg.usage = ev.usage ?? msg.usage;
        }
        break;
      case "error":
        throw new Error(`anthropic stream error: ${ev.error?.type ?? "unknown"}`);
    }
  }
  if (!msg) throw new Error("anthropic stream: no message_start");
  msg.content = blocks.filter(Boolean);
  return msg;
}

// ---- the pipeline ------------------------------------------------------------------

export async function callClaude(request: MessagesRequest, opts: CallOptions): Promise<CallResult> {
  const registry = opts.registry instanceof PeopleRegistry ? opts.registry : new PeopleRegistry(opts.registry);
  const s = new PiiSession(registry);
  const url = opts.url ?? "https://api.anthropic.com/v1/messages";
  const log = opts.log ?? (() => {});
  const working = maskRequest(s, request);
  const maxRounds = opts.maxToolRounds ?? 8;

  for (let round = 1; ; round++) {
    const body = JSON.stringify(working);
    await assertNoNeverSend(working, body, log);
    const res = await opts.fetch(url, {
      method: "POST",
      headers: {
        "content-type": "application/json",
        "anthropic-version": "2023-06-01",
        ...(opts.apiKey ? { "x-api-key": opts.apiKey } : {}),
      },
      body,
    });
    if (!res.ok) throw new Error(`anthropic http ${res.status}`); // never echo the body
    const raw: Message = working.stream ? await readStream(res.body!, s, opts.onText) : await res.json();

    const toolUses = raw.content.filter((b): b is ToolUseBlock => b.type === "tool_use");
    if (raw.stop_reason === "tool_use" && opts.tools && toolUses.length && round < maxRounds) {
      const results: ToolResultBlock[] = [];
      for (const tu of toolUses) {
        const fn = opts.tools[tu.name];
        if (!fn) {
          results.push({ type: "tool_result", tool_use_id: tu.id, content: "unknown tool", is_error: true });
          continue;
        }
        try {
          const out = await fn(s.rehydrateValue(tu.input));
          results.push({ type: "tool_result", tool_use_id: tu.id, content: maskToolResult(s, out) });
        } catch {
          results.push({ type: "tool_result", tool_use_id: tu.id, content: "tool failed", is_error: true });
        }
      }
      // The assistant turn goes back exactly as the model wrote it (already masked).
      working.messages = [...working.messages, { role: "assistant", content: raw.content }, { role: "user", content: results }];
      continue;
    }

    const message = rehydrateMessage(s, raw);
    for (const b of message.content) if (b.type === "text") s.checkOutput((b as TextBlock).text);
    for (const b of message.content) if (b.type === "tool_use") s.checkOutput(JSON.stringify((b as ToolUseBlock).input));
    return { message, flags: [...s.flags], rounds: round };
  }
}
