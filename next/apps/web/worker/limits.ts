import { DurableObject } from "cloudflare:workers";
import { admitKeep } from "vault/limits";
import type { Env } from "./env.ts";

/**
 * Counters, one object per name. Each name is a digest, so no object is named by an invite code: `read:<code>`
 * counts reads per day, `keeps:<code>` keeps made per day and ever. Each holds numbers, nothing else. Nothing is
 * counted per address (`reading/server`'s `MIN_CODE` says why). The rules live in `vault/limits`.
 */
export class Limits extends DurableObject<Env> {
  /** Count one read on `day`. False, and nothing counted, when `max` are already used. */
  async take(day: string, max: number): Promise<boolean> {
    const store = this.ctx.storage;
    const used = (await store.get<number>(day)) ?? 0;
    if (used >= max) return false;
    // Older days are of no use to anyone: drop them as we go.
    const old = [...(await store.list({ limit: 20 })).keys()].filter((k) => k !== day);
    if (old.length) await store.delete(old);
    await store.put(day, used + 1);
    return true;
  }

  /** Count one keep made with this invite today. */
  admit(day: string): Promise<"ok" | "today" | "ever"> {
    return admitKeep(this.ctx.storage, day);
  }

  /** Counters an earlier version kept per address set an alarm to forget themselves; let it. */
  override async alarm(): Promise<void> {
    await this.ctx.storage.deleteAll();
  }
}

async function hex(s: string): Promise<string> {
  const d = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(s));
  return Array.from(new Uint8Array(d), (b) => b.toString(16).padStart(2, "0")).join("");
}

/** The counter object for a name such as `read:<code>`, found by the name's digest. */
export async function counter(env: Env, name: string): Promise<DurableObjectStub<Limits>> {
  const ns = env.LIMITS as DurableObjectNamespace<Limits>;
  return ns.get(ns.idFromName(await hex(name)));
}
