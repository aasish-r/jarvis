import { env, SELF, runInDurableObject } from "cloudflare:test";
import type { UserVault } from "../src/vault";
import { b64uEncode } from "../src/crypto";

export const TOKEN = "test-spike-token";

export function newDek(): string {
  return b64uEncode(crypto.getRandomValues(new Uint8Array(32)));
}

export function uid(prefix = "u"): string {
  return `${prefix}_${crypto.randomUUID().slice(0, 8)}`;
}

export async function api<T = any>(userId: string, method: "GET" | "POST", path: string, body?: unknown) {
  const res = await SELF.fetch(`https://spike.test/v1/spike/u/${userId}${path}`, {
    method,
    headers: { authorization: `Bearer ${TOKEN}`, "content-type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  return { status: res.status, body: (await res.json()) as T };
}

export function stub(userId: string): DurableObjectStub<UserVault> {
  return env.USER_VAULT.get(env.USER_VAULT.idFromName(userId));
}

export type Captured = { url: string; init: RequestInit | undefined; body: string };

/** Replaces the vault's outgoing fetch with a mock that answers OAuth, FCM and Anthropic. */
export async function mockOutbound(userId: string, opts: { llmStatus?: number; llmText?: string; llmEcho?: boolean } = {}) {
  const calls: Captured[] = [];
  await runInDurableObject(stub(userId), (inst: UserVault) => {
    inst.fetchImpl = async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      const body = typeof init?.body === "string" ? init.body : "";
      calls.push({ url, init, body });
      if (url === "https://oauth2.googleapis.com/token")
        return Response.json({ access_token: "ya29.test", expires_in: 3600, token_type: "Bearer" });
      if (url.startsWith("https://fcm.googleapis.com/"))
        return Response.json({ name: "projects/jarvis-spike-test/messages/1" });
      if (url === "https://api.anthropic.com/v1/messages") {
        if (opts.llmStatus && opts.llmStatus !== 200) return Response.json({ type: "error" }, { status: opts.llmStatus });
        // T12: llmEcho replies with the (masked) prompt, so the rehydrated summary shows exactly what the job could read.
        const echo = opts.llmEcho ? String(JSON.parse(body).messages?.[0]?.content ?? "") : undefined;
        return Response.json({
          id: "msg_test",
          type: "message",
          role: "assistant",
          content: [{ type: "text", text: echo ?? opts.llmText ?? "Focus on the Goa repayment first." }],
        });
      }
      return new Response("unexpected", { status: 599 });
    };
  });
  return calls;
}

export async function keyStoreSize(userId: string) {
  return runInDurableObject(stub(userId), (inst: UserVault) => inst.keyStoreSizeForTest());
}
