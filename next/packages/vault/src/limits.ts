// Counters the Worker keeps in its `Limits` Durable Object, apart from Cloudflare so they can be tested. Each one
// holds numbers and times only: never an invite code, an address or anything anyone wrote. The object a counter
// lives in is named by a digest (of the invite, or of the address), so not even the name says whose it is.

/** The slice of Durable Object storage these need. `ctx.storage` fits it. */
export interface CountStore {
  get<T>(key: string): Promise<T | undefined>;
  put<T>(key: string, value: T): Promise<void>;
  delete(keys: string[]): Promise<unknown>;
  list<T>(options: { prefix: string }): Promise<Map<string, T>>;
}

export const CAPS = {
  /** Keeps one invite can make in a day, and ever. An invite is shared by a few people, not a crowd. */
  keepsPerDay: 10,
  keepsTotal: 100,
  /** Wrong invite codes one address may send before it waits, and how long they are remembered. */
  misses: 10,
  missWindowMs: 10 * 60_000,
};

/** Count one keep made with an invite on `day`. "today" or "ever", and nothing counted, when a cap is reached. */
export async function admitKeep(store: CountStore, day: string): Promise<"ok" | "today" | "ever"> {
  const total = (await store.get<number>("total")) ?? 0;
  const today = (await store.get<number>(`day:${day}`)) ?? 0;
  if (total >= CAPS.keepsTotal) return "ever";
  if (today >= CAPS.keepsPerDay) return "today";
  const old = [...(await store.list<number>({ prefix: "day:" })).keys()].filter((k) => k !== `day:${day}`);
  if (old.length) await store.delete(old);
  await store.put("total", total + 1);
  await store.put(`day:${day}`, today + 1);
  return "ok";
}

const recent = async (store: CountStore, now: number): Promise<number[]> =>
  ((await store.get<number[]>("misses")) ?? []).filter((t) => now - t < CAPS.missWindowMs && t <= now);

/** True when this address has sent too many wrong codes in the last few minutes. */
export async function tooManyMisses(store: CountStore, now: number): Promise<boolean> {
  return (await recent(store, now)).length >= CAPS.misses;
}

/** Count one wrong code. Returns when everything here may be forgotten: a few minutes from now. */
export async function addMiss(store: CountStore, now: number): Promise<number> {
  const list = await recent(store, now);
  list.push(now);
  await store.put("misses", list.slice(-CAPS.misses));
  return now + CAPS.missWindowMs;
}

/** A store in memory, for tests and for anything that runs without Cloudflare. */
export function memoryCounts(): CountStore & { size(): number } {
  const m = new Map<string, unknown>();
  return {
    get: async <T>(k: string) => m.get(k) as T | undefined,
    put: async (k, v) => void m.set(k, v),
    delete: async (keys) => {
      for (const k of keys) m.delete(k);
    },
    list: async <T>({ prefix }: { prefix: string }) =>
      new Map([...m].filter(([k]) => k.startsWith(prefix))) as Map<string, T>,
    size: () => m.size,
  };
}
