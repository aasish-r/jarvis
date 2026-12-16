// Deterministic stand-in for the Messages API (tests, benchmarks, and the mock upstream behind the
// proxy). Round 1 picks a tool from keywords; round 2 answers from the (masked) tool result, echoing
// placeholders so rehydration on the device is exercised.
import type { Message, MessagesRequest, TextBlock, ToolResultBlock } from "pii";

let n = 0;

function lastUser(req: MessagesRequest) {
  return [...req.messages].reverse().find((m) => m.role === "user");
}

function today(req: MessagesRequest): string {
  const sys = typeof req.system === "string" ? req.system : (req.system ?? []).map((b) => b.text).join(" ");
  return /Today is (\d{4}-\d{2}-\d{2})/.exec(sys)?.[1] ?? "2026-12-16";
}

export function mockClaude(req: MessagesRequest): Message {
  const id = `msg_mock_${++n}`;
  const base = { id, type: "message" as const, role: "assistant" as const, model: req.model, usage: { input_tokens: 0, output_tokens: 0 } };
  const u = lastUser(req);
  const blocks = typeof u?.content === "string" ? [{ type: "text", text: u.content }] : (u?.content ?? []);
  const results = blocks.filter((b): b is ToolResultBlock => b.type === "tool_result");
  if (results.length) {
    const body = results.map((r) => (typeof r.content === "string" ? r.content : (r.content ?? []).map((t) => t.text).join(""))).join("\n");
    let text = "Here is what I found.";
    try {
      const j = JSON.parse(body);
      if (j.total !== undefined && j.category) text = `You spent ₹${j.total} on ${j.category} (${j.transactions} transactions). Top: ${j.topMerchants?.map((m: any) => m.merchant).join(", ")}.`;
      else if (j.totalMinutes !== undefined) text = `You focused ${j.hours} hours over ${j.sessions} sessions. Biggest block: ${j.top?.[0]?.title ?? "none"}.`;
      else if (j.shown) text = `You have ${j.total} ${j.status} tasks. Next up: ${j.shown.slice(0, 3).map((t: any) => t.title).join("; ")}.`;
    } catch {
      /* plain text result */
    }
    return { ...base, content: [{ type: "text", text } as TextBlock], stop_reason: "end_turn" };
  }
  const q = blocks
    .filter((b): b is TextBlock => b.type === "text")
    .map((b) => b.text.toLowerCase())
    .join(" ");
  const t = today(req);
  const tool = (name: string, input: unknown): Message => ({
    ...base,
    content: [{ type: "tool_use", id: `toolu_mock_${n}`, name, input }],
    stop_reason: "tool_use",
  });
  if (/spen|spent|food|money/.test(q)) {
    const category = ["groceries", "transport", "utilities", "shopping", "entertainment", "health", "transfers", "rent"].find((c) => q.includes(c)) ?? "food";
    return tool("spending", { category, from: `${t.slice(0, 4)}-01-01`, to: t });
  }
  if (/focus/.test(q)) return tool("focus_sessions", { from: t, to: t });
  if (/task|todo|to-do/.test(q)) return tool("tasks", { status: "open", limit: 10 });
  return { ...base, content: [{ type: "text", text: "I can look up your spending, focus time and tasks." }], stop_reason: "end_turn" };
}
