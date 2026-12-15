import type { Message } from "../src/index.ts";

export type Reply = Message | { sse: string[] };

/** A fetch mock that records every outgoing body and replays scripted replies in order. */
export function mockFetch(replies: ((sentBody: any) => Reply)[]) {
  const bodies: string[] = [];
  let i = 0;
  const fetch = async (_url: any, init?: any): Promise<Response> => {
    const body = String(init?.body ?? "");
    bodies.push(body);
    const make = replies[Math.min(i++, replies.length - 1)]!;
    const r = make(JSON.parse(body));
    if ("sse" in r) {
      const enc = new TextEncoder();
      const stream = new ReadableStream<Uint8Array>({
        start(c) {
          for (const piece of r.sse) c.enqueue(enc.encode(piece));
          c.close();
        },
      });
      return new Response(stream, { headers: { "content-type": "text/event-stream" } });
    }
    return new Response(JSON.stringify(r), { headers: { "content-type": "application/json" } });
  };
  return { fetch: fetch as typeof globalThis.fetch, bodies };
}

export function textMessage(text: string, stop = "end_turn"): Message {
  return { id: "msg_1", type: "message", role: "assistant", model: "mock", content: [{ type: "text", text }], stop_reason: stop };
}

export function toolMessage(name: string, input: unknown, text = "Let me do that."): Message {
  return {
    id: "msg_2",
    type: "message",
    role: "assistant",
    model: "mock",
    content: [
      { type: "text", text },
      { type: "tool_use", id: "toolu_01", name, input },
    ],
    stop_reason: "tool_use",
  };
}

/** Serialise a message as Anthropic SSE events, text and tool input split into the given chunks. */
export function sseFor(textChunks: string[], tool?: { name: string; jsonChunks: string[] }, stop = "end_turn"): string[] {
  const ev = (type: string, data: unknown) => `event: ${type}\ndata: ${JSON.stringify({ type, ...(data as object) })}\n\n`;
  const out = [ev("message_start", { message: { id: "msg_s", type: "message", role: "assistant", model: "mock", content: [], stop_reason: null } })];
  out.push(ev("content_block_start", { index: 0, content_block: { type: "text", text: "" } }));
  for (const t of textChunks) out.push(ev("content_block_delta", { index: 0, delta: { type: "text_delta", text: t } }));
  out.push(ev("content_block_stop", { index: 0 }));
  if (tool) {
    out.push(ev("content_block_start", { index: 1, content_block: { type: "tool_use", id: "toolu_s", name: tool.name, input: {} } }));
    for (const j of tool.jsonChunks) out.push(ev("content_block_delta", { index: 1, delta: { type: "input_json_delta", partial_json: j } }));
    out.push(ev("content_block_stop", { index: 1 }));
  }
  out.push(ev("message_delta", { delta: { stop_reason: tool ? "tool_use" : stop }, usage: { output_tokens: 1 } }));
  out.push(ev("message_stop", {}));
  return out;
}
