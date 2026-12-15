// The nightly-summary LLM step behind a small interface. T8 wraps a PII layer (spikes/pii) around
// this: it can pseudonymise `tasks` before calling `summarize` and restore placeholders in the
// returned text, or replace `summarizer` on the vault with its own Summarizer.
export interface PlainTask {
  id: string;
  title: string;
  notes: string | null;
  amountPaise: number | null;
  status: string;
  dueAt: number;
}

export interface SummarizeDeps {
  fetch: typeof fetch;
  apiKey: string;
  model: string;
}

export type Summarizer = (tasks: PlainTask[], deps: SummarizeDeps) => Promise<string>;

export const ANTHROPIC_URL = "https://api.anthropic.com/v1/messages";
export const SUMMARY_MODEL = "claude-haiku-5-5";

export class LlmError extends Error {
  constructor(public status: number) {
    super(`llm-${status}`);
    this.name = "LlmError";
  }
}

export function buildPrompt(tasks: PlainTask[]): string {
  const lines = tasks.map((t, i) => {
    const amount = t.amountPaise == null ? "" : ` (amount: ₹${(t.amountPaise / 100).toFixed(2)})`;
    const notes = t.notes ? ` — ${t.notes}` : "";
    return `${i + 1}. ${t.title}${amount}${notes}`;
  });
  return `Here are my open tasks for today:\n${lines.join("\n")}\n\nWrite a short, friendly summary (at most 4 sentences) of what I should focus on.`;
}

export const summarize: Summarizer = async (tasks, deps) => {
  const res = await deps.fetch(ANTHROPIC_URL, {
    method: "POST",
    headers: {
      "x-api-key": deps.apiKey,
      "anthropic-version": "2023-06-01",
      "content-type": "application/json",
    },
    body: JSON.stringify({
      model: deps.model,
      max_tokens: 400,
      system: "You summarise a person's task list for their evening review. Be brief.",
      messages: [{ role: "user", content: buildPrompt(tasks) }],
    }),
  });
  if (!res.ok) throw new LlmError(res.status);
  const j = (await res.json()) as { content?: { type: string; text?: string }[] };
  return (j.content ?? [])
    .filter((c) => c.type === "text")
    .map((c) => c.text ?? "")
    .join("");
};
