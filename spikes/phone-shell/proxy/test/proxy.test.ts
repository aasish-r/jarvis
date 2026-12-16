import { env, SELF } from "cloudflare:test";
import { afterEach, describe, expect, it, vi } from "vitest";
import { handle, type LogEntry } from "../src/index";
import canaries from "../../../contracts/canaries.json";

const TOKEN = "test-spike-token"; // pragma: allowlist secret
const masked = {
  model: "claude-haiku-5-5",
  max_tokens: 512,
  system: "You are Jarvis. Copy tokens in double square brackets exactly.",
  messages: [{ role: "user", content: "What did [[P1|friend]] ask me about [[DOC:pan]]?" }],
};
const reply = { id: "msg_1", type: "message", role: "assistant", model: "claude-haiku-5-5", content: [{ type: "text", text: "ok" }], stop_reason: "end_turn" };

function harness() {
  const calls: { url: string; init: RequestInit }[] = [];
  const logs: LogEntry[] = [];
  const deps = {
    fetch: (async (url: string, init: RequestInit) => {
      calls.push({ url, init });
      return new Response(JSON.stringify(reply), { status: 200, headers: { "content-type": "application/json" } });
    }) as unknown as typeof fetch,
    log: (e: LogEntry) => logs.push({ ...e }),
  };
  return { calls, logs, deps };
}

const post = (body: unknown, headers: Record<string, string> = { authorization: `Bearer ${TOKEN}` }) =>
  new Request("https://chat.test/v1/messages", { method: "POST", headers: { "content-type": "application/json", origin: "https://localhost", ...headers }, body: typeof body === "string" ? body : JSON.stringify(body) });

describe("jarvis-spike-chat proxy", () => {
  afterEach(() => vi.restoreAllMocks());

  it("forwards a masked request with the server-held key and logs a content-free entry", async () => {
    const { calls, logs, deps } = harness();
    const res = await handle(post(masked), env, deps);
    expect(res.status).toBe(200);
    expect(res.headers.get("access-control-allow-origin")).toBe("https://localhost");
    expect(await res.json()).toEqual(reply);
    expect(calls).toHaveLength(1);
    expect(calls[0]!.url).toBe("https://anthropic.test/v1/messages");
    expect((calls[0]!.init.headers as Record<string, string>)["x-api-key"]).toBe("test-anthropic-key");
    expect(calls[0]!.init.body).toBe(JSON.stringify(masked)); // bytes untouched
    expect(logs).toHaveLength(1);
    const e = logs[0]!;
    expect(e).toMatchObject({ status: 200, outcome: "forwarded", canaryHits: 0, detectorHits: 0, model: "claude-haiku-5-5" });
    expect(e.requestBytes).toBe(JSON.stringify(masked).length);
    // The entry is content-free: no string field carries request text.
    expect(JSON.stringify(e)).not.toContain("Jarvis");
    expect(JSON.stringify(e)).not.toContain("[[");
  });

  it("refuses (never forwards) a request that carries any canary, and logs only the count", async () => {
    const all = [...Object.values(canaries.never_send).flat(), ...Object.values(canaries.pseudonymise).flat()];
    for (const c of all) {
      const { calls, logs, deps } = harness();
      const res = await handle(post({ ...masked, messages: [{ role: "user", content: `note: ${c}` }] }), env, deps);
      expect(res.status, c.length.toString()).toBe(422);
      expect(calls).toHaveLength(0);
      expect(logs[0]!.canaryHits + logs[0]!.detectorHits).toBeGreaterThan(0);
      expect(JSON.stringify(logs[0])).not.toContain(c);
    }
  });

  it("catches a canary hidden by JSON unicode escapes", async () => {
    const { calls, deps } = harness();
    const raw = JSON.stringify(masked).replace("[[P1|friend]]", "R\\u006fhan Iyer");
    expect((await handle(post(raw), env, deps)).status).toBe(422);
    expect(calls).toHaveLength(0);
  });

  it("requires the spike token, an allowed model and a sane max_tokens", async () => {
    const { calls, deps } = harness();
    expect((await handle(post(masked, {}), env, deps)).status).toBe(401);
    expect((await handle(post(masked, { authorization: "Bearer nope" }), env, deps)).status).toBe(401);
    expect((await handle(post({ ...masked, model: "claude-opus-5-5" }), env, deps)).status).toBe(400);
    expect((await handle(post({ ...masked, max_tokens: 100000 }), env, deps)).status).toBe(400);
    expect((await handle(post("{not json"), env, deps)).status).toBe(400);
    expect(calls).toHaveLength(0);
  });

  it("is closed until both secrets are set", async () => {
    const { calls, deps } = harness();
    const res = await handle(post(masked), { ...env, ANTHROPIC_API_KEY: undefined }, deps);
    expect(res.status).toBe(503);
    expect(calls).toHaveLength(0);
  });

  it("answers CORS preflight for the shell origin only", async () => {
    const pre = (origin: string) => handle(new Request("https://chat.test/v1/messages", { method: "OPTIONS", headers: { origin } }), env);
    expect((await pre("https://localhost")).headers.get("access-control-allow-origin")).toBe("https://localhost");
    expect((await pre("https://evil.example")).headers.get("access-control-allow-origin")).toBeNull();
  });

  it("runs as the deployed Worker (SELF) with a mocked Anthropic", async () => {
    const spy = vi.spyOn(globalThis, "fetch").mockImplementation(async () => new Response(JSON.stringify(reply), { status: 200 }));
    const res = await SELF.fetch(post(masked));
    expect(res.status).toBe(200);
    expect(spy).toHaveBeenCalledTimes(1);
    const log = await SELF.fetch("https://chat.test/log", { headers: { authorization: `Bearer ${TOKEN}` } });
    const entries = (await log.json()) as LogEntry[];
    expect(entries.at(-1)).toMatchObject({ outcome: "forwarded", canaryHits: 0 });
    expect((await SELF.fetch("https://chat.test/log")).status).toBe(401);
  });
});
