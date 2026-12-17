import { DurableObject } from "cloudflare:workers";
import type { Env } from "./env.ts";

/** Counts reads per invite code per day. One object per code; it holds a day and a number, nothing else. */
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
}
