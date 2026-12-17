// Counters the Worker keeps in its `Limits` Durable Object, apart from Cloudflare so they can be tested. Each one
// holds numbers only: never an invite code, an address or anything anyone wrote. The object a counter lives in is
// named by a digest of the invite code. Invite codes are long and random, so the digest can't be reversed by
// trying them; nothing is counted per address.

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
