import type { Item } from "days";
import { afterEach, describe, expect, it } from "vitest";
import {
  createKeep,
  isKeepError,
  type Keep,
  type KeepOptions,
  makeCode,
  memoryStore,
  openKeep,
  peekKeep,
  resumeKeep,
} from "../src/index.ts";
import { deriveKeys, prove } from "../src/keys.ts";
import { LIMITS } from "../src/server.ts";
import { cloud, INVITE } from "./cloud.ts";

// Invented people, places, amounts and refs. None of it may reach the server readable.
const goa: Item = {
  id: "item-goa-7f3",
  of: null,
  title: "Goa with Ravi",
  hue: "coral",
  when: { from: "2027-01-15", to: "2027-01-17" },
  yes: false,
  amount: -23750,
  basis: { kind: "mail", note: "Kestrel Air booking", on: "2026-12-16", ref: "msg-kestrel-88121" },
};
const shop: Item = {
  id: "item-shop-2b9",
  of: null,
  title: "Pottery shop opening",
  hue: "teal",
  when: { from: "2027-02-28" },
  yes: true,
};
const longRun: Item = {
  id: "item-long-c41",
  of: "item-race-a10",
  title: "Long run",
  hours: 3,
  flex: true,
  yes: true,
  when: { rule: { days: "-----S-", from: "2026-12-19", moved: { "2027-01-16": "2027-01-12" } } },
};
const PLANTED = [
  "Goa with Ravi",
  "23750",
  "2027-01-15",
  "2027-01-17",
  "Kestrel",
  "msg-kestrel-88121",
  "Pottery shop",
  "item-goa-7f3",
  "item-shop-2b9",
  "2027-01-12",
];

const byId = (items: Item[]) => [...items].sort((a, b) => a.id.localeCompare(b.id));
const base = "http://keep.test";

function opts(c: ReturnType<typeof cloud>, extra: Partial<KeepOptions> = {}): KeepOptions {
  return { fetch: c.fetch, store: memoryStore(), base, pause: 1, ...extra };
}

async function failure(p: Promise<unknown>): Promise<string> {
  try {
    await p;
  } catch (e) {
    return isKeepError(e) ? e.kind : `not a keep error: ${String(e)}`;
  }
  return "no failure";
}

const saved = { ...LIMITS };
afterEach(() => Object.assign(LIMITS, saved));

describe("a keep on two devices", () => {
  it("opens on a second device with everything the first one kept", async () => {
    const c = cloud();
    const a = await createKeep({ ...opts(c), invite: INVITE });
    expect(await a.sync([goa, shop, longRun])).toEqual([goa, shop, longRun]);
    expect(a.status()).toMatchObject({ waiting: 0, offline: false, warning: null });

    const b = await openKeep(a.code, opts(c));
    expect(byId(await b.sync([]))).toEqual(byId([goa, shop, longRun]));
  });

  it("carries edits and deletes both ways, and the later edit of one item wins", async () => {
    const c = cloud();
    let t = 1_000_000;
    const now = () => t;
    const a = await createKeep({ ...opts(c, { now }), invite: INVITE });
    let onA = await a.sync([goa, shop, longRun]);
    const b = await openKeep(a.code, opts(c, { now }));
    let onB = await b.sync([]);

    t += 1000;
    onA = await a.sync(onA.map((i) => (i.id === goa.id ? { ...i, yes: true } : i)));
    t += 1000;
    // B hasn't seen A's yes. B's later edit of the same item wins whole, as the newest copy.
    onB = await b.sync(
      onB.filter((i) => i.id !== shop.id).map((i) => (i.id === goa.id ? { ...i, title: "Goa, later" } : i)),
    );
    onA = await a.sync(onA);
    onB = await b.sync(onB);

    expect(byId(onA)).toEqual(byId(onB));
    expect(onA.find((i) => i.id === shop.id)).toBeUndefined();
    expect(onA.find((i) => i.id === goa.id)).toEqual({ ...goa, title: "Goa, later" });
  });

  it("an edit made after seeing another device's edit wins, even if this device's clock is behind", async () => {
    const c = cloud();
    let ta = 5_000_000;
    const a = await createKeep({ ...opts(c, { now: () => ta }), invite: INVITE });
    await a.sync([goa]);
    const b = await openKeep(a.code, opts(c, { now: () => 1_000 })); // B's clock is far behind
    const onB = await b.sync([]);
    await b.sync(onB.map((i) => ({ ...i, yes: true })));
    ta += 1;
    expect(await a.sync([goa])).toEqual([{ ...goa, yes: true }]);
  });

  it("a call made before the last answer came back doesn't undo what that answer brought", async () => {
    const c = cloud();
    const a = await createKeep({ ...opts(c), invite: INVITE });
    await a.sync([goa, shop]);
    const b = await openKeep(a.code, opts(c));
    // Two calls with the same empty list, the second made before the first answered.
    const [first, second] = await Promise.all([b.sync([]), b.sync([])]);
    expect(byId(first)).toEqual(byId([goa, shop]));
    expect(byId(second)).toEqual(byId([goa, shop]));
    expect(byId(await openKeep(a.code, opts(c)).then((k) => k.sync([])))).toEqual(byId([goa, shop]));
  });

  it("an item deleted right after it arrived stays deleted", async () => {
    const c = cloud();
    const a = await createKeep({ ...opts(c), invite: INVITE });
    await a.sync([goa]);
    const b = await openKeep(a.code, { ...opts(c), bring: [shop] });
    await b.sync([shop]);
    // B's list was [shop]; goa arrives, and the person deletes it at once: the same list as before.
    expect(byId(await b.sync([shop]))).toEqual([shop]);
    expect(await a.sync([goa])).toEqual([shop]);
  });

  it("picks up where it left off after a reload", async () => {
    const c = cloud();
    const store = memoryStore();
    const a = await createKeep({ ...opts(c, { store }), invite: INVITE });
    await a.sync([goa]);
    const again = await resumeKeep(opts(c, { store }));
    expect(again?.code).toBe(a.code);
    expect(await again?.sync([goa, shop])).toEqual([goa, shop]);
    expect(await resumeKeep(opts(c))).toBeNull();
  });
});

describe("a keep link someone else sent", () => {
  // Meera made a keep and sent its link. Ravi's device has weeks of its own, with a keep of its own.
  const ravis: Item = { ...shop, id: "item-ravi-own", title: "Ravi school fees", amount: -85000 };

  it("can be looked at first: nothing joins, nothing is stored, nothing local is sent", async () => {
    const c = cloud();
    let t = 2_000_000;
    const meera = await createKeep({ ...opts(c, { now: () => t }), invite: INVITE });
    await meera.sync([goa, shop]);
    t += 5000;
    await meera.sync([{ ...goa, yes: true }, shop]);
    const before = c.sent.length;
    const peek = await peekKeep(meera.code, { fetch: c.fetch, base, pause: 1 });
    expect(peek.ok && byId(peek.items)).toEqual(byId([{ ...goa, yes: true }, shop]));
    expect(peek.ok && peek.changedAt).toBeGreaterThanOrEqual(t);
    // Only reads went out.
    expect(c.sent.slice(before).every((r) => r.method === "GET" && r.body === "")).toBe(true);
    expect(await peekKeep(makeCode(), { fetch: c.fetch, base, pause: 1 })).toEqual({ ok: false, failure: "unknown" });
    expect(await peekKeep("not-a-code", { fetch: c.fetch, base })).toEqual({ ok: false, failure: "code" });
  });

  it("won't replace this device's own keep unless asked, and asks before sending anything", async () => {
    const c = cloud();
    const meera = await createKeep({ ...opts(c), invite: INVITE });
    await meera.sync([goa]);
    const store = memoryStore();
    const own = await createKeep({ ...opts(c, { store }), invite: INVITE });
    await own.sync([ravis]);
    const before = c.sent.length;
    expect(await failure(openKeep(meera.code, opts(c, { store })))).toBe("replace");
    expect(c.sent.length).toBe(before);
    expect((await resumeKeep(opts(c, { store })))?.code).toBe(own.code);
    const swapped = await openKeep(meera.code, { ...opts(c, { store }), replace: true });
    expect(swapped.code).toBe(meera.code);
  });

  it("joins none of this device's items unless they are brought on purpose", async () => {
    const c = cloud();
    const meera = await createKeep({ ...opts(c), invite: INVITE });
    await meera.sync([goa]);
    // The app hands over everything it has, as sync asks; without `bring` none of it goes.
    const opened = await openKeep(meera.code, opts(c));
    expect(await opened.sync([ravis])).toEqual([goa]);
    expect(await meera.sync([goa])).toEqual([goa]);
    // Brought on purpose, it joins, and the keep's maker sees it.
    const brought = await openKeep(meera.code, { ...opts(c), bring: [ravis] });
    expect(byId(await brought.sync([ravis]))).toEqual(byId([goa, ravis]));
    expect(byId(await meera.sync([goa]))).toEqual(byId([goa, ravis]));
  });

  it("a call queued behind the first sync, or made after a reload, still sends nothing of this device's", async () => {
    const c = cloud();
    const meera = await createKeep({ ...opts(c), invite: INVITE });
    await meera.sync([goa]);
    const store = memoryStore();
    const opened = await openKeep(meera.code, opts(c, { store }));
    // The tab wakes up while the first sync is still running, with the old list still on screen.
    const [first, second] = await Promise.all([opened.sync([]), opened.sync([ravis])]);
    expect(first).toEqual([goa]);
    expect(second).toEqual([goa]);
    expect(await meera.sync([goa])).toEqual([goa]);
    // The page is reloaded before the keep's own list was saved here: the old list comes back with it.
    const again = await resumeKeep(opts(c, { store }));
    expect(await again?.sync([ravis])).toEqual([goa]);
    expect(await meera.sync([goa])).toEqual([goa]);
    // From then on it is an ordinary keep: what is added here reaches the other device.
    expect(byId((await again?.sync([goa, ravis])) ?? [])).toEqual(byId([goa, ravis]));
    expect(byId(await meera.sync([goa]))).toEqual(byId([goa, ravis]));
  });
});

describe("opening other weeks on a device that has its own", () => {
  const ravis: Item = { ...shop, id: "item-ravi-own", title: "Ravi school fees", amount: -85000 };

  /** A fetch that waits at the gate for requests to one keep. */
  function gate(c: ReturnType<typeof cloud>) {
    let open = () => {};
    const shut = new Promise<void>((r) => {
      open = r;
    });
    let reached = () => {};
    const waiting = new Promise<void>((r) => {
      reached = r;
    });
    const held: typeof fetch = async (...a) => {
      reached();
      await shut;
      return c.fetch(...a);
    };
    return { held, open, waiting };
  }

  it("an old sync that ends late can't take the device back, and deletes nothing from the old keep", async () => {
    const c = cloud();
    const meera = await createKeep({ ...opts(c), invite: INVITE });
    await meera.sync([goa]);
    const store = memoryStore();
    const own = await createKeep({ ...opts(c, { store }), invite: INVITE });
    await own.sync([ravis]);
    const g = gate(c);
    const slow = await resumeKeep(opts(c, { store, fetch: g.held }), own.code);
    const late = slow?.sync([ravis]);
    await g.waiting;
    const opened = await openKeep(meera.code, { ...opts(c, { store }), replace: true });
    expect(await opened.sync([])).toEqual([goa]);
    g.open();
    await late;
    // The store is on the opened keep, whatever the old one finished.
    const after = await resumeKeep(opts(c, { store }), meera.code);
    expect(after?.code).toBe(meera.code);
    expect(after?.from).toBe("link");
    expect(await after?.sync([goa])).toEqual([goa]);
    // The old one stops here, and its own weeks are whole on the server.
    expect(await slow?.sync([])).toEqual([]);
    expect(slow?.status().warning).toBe("elsewhere");
    expect(await openKeep(own.code, opts(c)).then((k) => k.sync([]))).toEqual([ravis]);
  });

  it("a page closed, or a network lost, while opening leaves the device with its own keep", async () => {
    const c = cloud();
    const meera = await createKeep({ ...opts(c), invite: INVITE });
    await meera.sync([goa]);
    const store = memoryStore();
    const own = await createKeep({ ...opts(c, { store }), invite: INVITE });
    await own.sync([ravis]);
    let down = false;
    const flaky: typeof fetch = (...a) => (down ? Promise.reject(new TypeError("down")) : c.fetch(...a));
    const opened = await openKeep(meera.code, { ...opts(c, { store, fetch: flaky }), replace: true });
    down = true;
    await opened.sync([]);
    expect(opened.status()).toMatchObject({ joining: true, offline: true });
    const back = await resumeKeep(opts(c, { store }), own.code);
    expect(back?.code).toBe(own.code);
    expect(await back?.sync([ravis])).toEqual([ravis]);
    expect(await meera.sync([goa])).toEqual([goa]);
  });

  it("a list that came from other weeks is never sent, not even an item whose id the sender guessed", async () => {
    const c = cloud();
    const meera = await createKeep({ ...opts(c), invite: INVITE });
    const guessed: Item = { ...goa, id: ravis.id, title: "A guess", amount: -1 };
    await meera.sync([goa, guessed]);
    const store = memoryStore();
    const opened = await openKeep(meera.code, opts(c, { store }));
    await opened.sync([]);
    // Closed before the app saved the new list: the old one is still what it has, and it says so.
    const again = await resumeKeep(opts(c, { store }), null);
    expect(again?.status().joining).toBe(true);
    expect(byId((await again?.sync([ravis])) ?? [])).toEqual(byId([goa, guessed]));
    expect(byId(await meera.sync([goa, guessed]))).toEqual(byId([goa, guessed]));
  });

  it("a keep just made here takes this device's list, even if the page closed before it was sent", async () => {
    const c = cloud();
    const store = memoryStore();
    const own = await createKeep({ ...opts(c, { store }), invite: INVITE });
    const again = await resumeKeep(opts(c, { store }), null);
    expect(await again?.sync([ravis])).toEqual([ravis]);
    expect(await openKeep(own.code, opts(c)).then((k) => k.sync([]))).toEqual([ravis]);
  });
});

describe("what the server can see", () => {
  it("holds none of the planted words, dates, amounts, ids or the code, and was sent none of them", async () => {
    const c = cloud();
    const a = await createKeep({ ...opts(c), invite: INVITE });
    await a.sync([goa, shop, longRun]);
    const b = await openKeep(a.code, opts(c));
    await b.sync([]);
    const tables = c.dump();
    const wire = JSON.stringify(c.sent);
    const secrets = [...PLANTED, a.code, a.code.replace(/-/g, "")];
    for (const s of secrets) {
      expect(tables).not.toContain(s);
      expect(wire).not.toContain(s);
    }
    // Record ids are unrelated to item ids, and bodies come in a few fixed sizes.
    const v = [...c.vaults.values()][0];
    const rows = v?.db().prepare("SELECT id, body FROM records").all() as { id: string; body: string }[];
    expect(rows).toHaveLength(3);
    expect(new Set(rows.map((r) => r.body.length)).size).toBe(1);
  });
});

describe("refusals", () => {
  it("catches a typo before any request, and a wrong code finds nothing", async () => {
    const c = cloud();
    const a = await createKeep({ ...opts(c), invite: INVITE });
    await a.sync([goa]);
    const before = c.sent.length;
    const typo = a.code.slice(0, -1) + (a.code.endsWith("A") ? "B" : "A");
    expect(await failure(openKeep(typo, opts(c)))).toBe("code");
    expect(c.sent.length).toBe(before);
    expect(await failure(openKeep(makeCode(), opts(c)))).toBe("unknown");
  });

  it("refuses an invite shorter than 16 characters unless the server is on localhost", async () => {
    expect(await failure(createKeep({ ...opts(cloud("test")), invite: "test" }))).toBe("invite");
    const local = { ...opts(cloud("test")), base: "http://localhost:8787" };
    expect(await failure(createKeep({ ...local, invite: "test" }))).toBe("no failure");
  });

  it("never turns away a right invite after wrong ones, and caps keeps per invite with its own answer", async () => {
    const c = cloud();
    for (let i = 0; i < 30; i++)
      expect(await failure(createKeep({ ...opts(c), invite: `guess-guess-guess-${i}` }))).toBe("invite");
    // Wrong invites from the same place, many of them, change nothing for the right one.
    expect(await failure(createKeep({ ...opts(c), invite: INVITE }))).toBe("no failure");
    // Nine more today, then no more until tomorrow, said as such and asked once, not again and again.
    for (let i = 0; i < 9; i++) expect(await failure(createKeep({ ...opts(c), invite: INVITE }))).toBe("no failure");
    const before = c.sent.length;
    expect(await failure(createKeep({ ...opts(c), invite: INVITE }))).toBe("today");
    expect(c.sent.length - before).toBe(1);
    c.clock.now += 24 * 3600_000;
    expect(await failure(createKeep({ ...opts(c), invite: INVITE }))).toBe("no failure");
    // The counters hold numbers and times only, under a name that is not the invite itself on Cloudflare.
    for (const store of c.counts.values())
      expect(JSON.stringify([...(await store.list({ prefix: "" }))])).not.toContain(INVITE);
  });

  it("needs a valid invite to make a keep", async () => {
    expect(await failure(createKeep({ ...opts(cloud()), invite: "nope" }))).toBe("invite");
    expect(await failure(createKeep({ ...opts(cloud(undefined)), invite: "" }))).toBe("invite");
    expect(await failure(createKeep({ ...opts(cloud(`alpha, ${INVITE} ,beta`)), invite: INVITE }))).toBe("no failure");
  });

  it("answers a wrong proof exactly as it answers a keep that doesn't exist", async () => {
    const c = cloud();
    const a = await createKeep({ ...opts(c), invite: INVITE });
    await a.sync([goa]);
    const mine = await deriveKeys(a.code);
    const stranger = await deriveKeys(makeCode());
    const ask = async (vault: string) => {
      const path = `/api/vault/${vault}/records?since=0`;
      const res = await c.fetch(base + path, {
        headers: { authorization: await prove(stranger, "GET", path, new Uint8Array(0), Date.now()) },
      });
      return [res.status, await res.text()];
    };
    const wrong = await ask(mine.vault);
    expect(wrong).toEqual([404, '{"error":"unknown"}']);
    expect(await ask(stranger.vault)).toEqual(wrong);
    const none = await c.fetch(`${base}/api/vault/${mine.vault}/records?since=0`);
    expect([none.status, await none.text()]).toEqual(wrong);
  });

  it("refuses a request played again", async () => {
    const c = cloud();
    const a = await createKeep({ ...opts(c), invite: INVITE });
    await a.sync([goa]);
    await a.sync([{ ...goa, yes: true }]);
    const before = c.dump();
    for (const r of c.sent.filter((s) => s.method !== "PUT")) {
      const res = await c.fetch(r.url, { method: r.method, headers: r.headers, body: r.body || undefined });
      expect(res.status).toBe(404);
    }
    // The tables hold only the nonces of the last few minutes beside the records; the records are unchanged.
    const records = (d: string) => d.split("\n").filter((l) => l.includes('"body"'));
    expect(records(c.dump())).toEqual(records(before));
  });

  it("refuses a request signed for another path or another body", async () => {
    const c = cloud();
    const a = await createKeep({ ...opts(c), invite: INVITE });
    await a.sync([goa]);
    const keys = await deriveKeys(a.code);
    const path = `/api/vault/${keys.vault}/records?since=0`;
    const auth = await prove(keys, "GET", path, new Uint8Array(0), Date.now());
    const other = await c.fetch(`${base}/api/vault/${keys.vault}/records?since=1`, {
      headers: { authorization: auth },
    });
    expect(other.status).toBe(404);
    const del = await c.fetch(`${base}/api/vault/${keys.vault}`, {
      method: "DELETE",
      headers: { authorization: auth },
    });
    expect(del.status).toBe(404);
  });

  it("corrects for a device clock that is far off", async () => {
    const c = cloud();
    c.clock.now = Date.now() + 3 * 3600_000;
    const a = await createKeep({ ...opts(c), invite: INVITE });
    expect(await a.sync([goa])).toEqual([goa]);
    expect(a.status().offline).toBe(false);
  });

  it("slows down a flood of requests", async () => {
    const c = cloud();
    const a = await createKeep({ ...opts(c), invite: INVITE });
    const keys = await deriveKeys(a.code);
    const path = `/api/vault/${keys.vault}/records?since=0`;
    const statuses: number[] = [];
    for (let i = 0; i < LIMITS.rate + 1; i++) {
      const authorization = await prove(keys, "GET", path, new Uint8Array(0), Date.now());
      statuses.push((await c.fetch(base + path, { headers: { authorization } })).status);
    }
    expect(statuses.at(-1)).toBe(429);
    c.clock.now += 61_000;
    expect(await a.sync([goa])).toEqual([goa]);
  });
});

describe("a server that misbehaves", () => {
  async function twoDevices() {
    const c = cloud();
    const a = await createKeep({ ...opts(c), invite: INVITE });
    await a.sync([goa, shop]);
    const db = [...c.vaults.values()][0]?.db();
    if (!db) throw new Error("no vault");
    return { c, a, db };
  }

  it("a changed body is ignored and said, never taken in", async () => {
    const { c, a, db } = await twoDevices();
    const row = db.prepare("SELECT id, body FROM records LIMIT 1").get() as { id: string; body: string };
    const i = Math.floor(row.body.length / 2);
    const flipped = row.body.slice(0, i) + (row.body[i] === "A" ? "B" : "A") + row.body.slice(i + 1);
    db.prepare("UPDATE records SET body = ? WHERE id = ?").run(flipped, row.id);
    const b = await openKeep(a.code, opts(c));
    const got = await b.sync([]);
    expect(got).toHaveLength(1);
    expect([goa, shop]).toContainEqual(got[0]);
    expect(b.status().warning).toBe("changed-on-server");
    expect(await a.sync([goa, shop])).toEqual([goa, shop]);
  });

  it("bodies swapped between records fail to open", async () => {
    const { c, a, db } = await twoDevices();
    const [r1, r2] = db.prepare("SELECT id, body FROM records").all() as { id: string; body: string }[];
    if (!r1 || !r2) throw new Error("two records expected");
    db.prepare("UPDATE records SET body = ? WHERE id = ?").run(r2.body, r1.id);
    db.prepare("UPDATE records SET body = ? WHERE id = ?").run(r1.body, r2.id);
    const b = await openKeep(a.code, opts(c));
    expect(await b.sync([])).toEqual([]);
    expect(b.status().warning).toBe("changed-on-server");
  });

  it("a body from another keep fails to open", async () => {
    const { c, a, db } = await twoDevices();
    const other = await createKeep({ ...opts(c), invite: INVITE });
    await other.sync([{ ...goa, title: "Someone else’s trip" }]);
    const otherDb = [...c.vaults.values()][1]?.db();
    const foreign = otherDb?.prepare("SELECT body FROM records").get() as { body: string };
    db.prepare("UPDATE records SET body = ?").run(foreign.body);
    const b = await openKeep(a.code, opts(c));
    expect(await b.sync([])).toEqual([]);
    expect(b.status().warning).toBe("changed-on-server");
  });

  it("drops an item of the wrong shape, written by someone holding the code, and keeps the rest", async () => {
    const c = cloud();
    const a = await createKeep({ ...opts(c), invite: INVITE });
    // Whoever holds the code can lock anything: these are not items this app could show.
    const wrong = [
      { id: "bad-title", of: null, title: { x: 1 }, when: { from: "2027-01-09" }, yes: true },
      { id: "bad-when", of: null, title: "Gym", when: { from: "not-a-day" }, yes: true },
      { id: "bad-rule", of: null, title: "Gym", when: { rule: { days: "every", from: "2027-01-09" } }, yes: true },
      { id: "bad-amount", of: null, title: "Gym", when: null, yes: true, amount: "lots" },
      { id: "bad-basis", of: null, title: "Gym", when: null, yes: true, basis: { kind: "rumour", note: "", on: "x" } },
      { id: "bad-yes", of: null, title: "Gym", when: null },
    ] as unknown as Item[];
    await a.sync([goa, ...wrong, { ...shop, extra: "<script>" } as Item]);
    const peek = await peekKeep(a.code, opts(c));
    expect(peek.ok && byId(peek.items)).toEqual(byId([goa, shop]));
    const b = await openKeep(a.code, opts(c));
    expect(byId(await b.sync([]))).toEqual(byId([goa, shop]));
    expect(b.status().warning).toBe("unreadable");
  });

  it("an older copy of a record is noticed and the newer one put back", async () => {
    const { a, db } = await twoDevices();
    const old = db.prepare("SELECT id, body FROM records").all() as { id: string; body: string }[];
    await a.sync([{ ...goa, yes: true }, shop]);
    for (const r of old) db.prepare("UPDATE records SET body = ?, seq = seq + 10 WHERE id = ?").run(r.body, r.id);
    db.prepare("UPDATE meta SET v = CAST(v AS INTEGER) + 20 WHERE k = 'seq'").run();
    expect(await a.sync([{ ...goa, yes: true }, shop])).toEqual([{ ...goa, yes: true }, shop]);
    expect(a.status().warning).toBe("older-copy");
    a.clearWarning();
    expect(a.status().warning).toBeNull();
    // The newer copy is back on the server, so a new device gets it.
    expect(a.status().waiting).toBe(0);
  });

  it("a whole keep wound back is noticed", async () => {
    const { a, db } = await twoDevices();
    await a.sync([{ ...goa, yes: true }, shop]);
    db.prepare("UPDATE meta SET v = '1' WHERE k = 'seq'").run();
    await a.sync([{ ...goa, yes: true }, shop]);
    expect(a.status().warning).toBe("older-copy");
  });
});

describe("forgetting", () => {
  it("deletes everything on the server; other devices keep what they have", async () => {
    const c = cloud();
    const a = await createKeep({ ...opts(c), invite: INVITE });
    await a.sync([goa, shop]);
    const b = await openKeep(a.code, opts(c));
    const onB = await b.sync([]);
    await a.forget();
    // Only a tombstone is left: the time of the delete and the nonces of the last few minutes. No record, no key.
    const left = (d: string) => d.split("\n").filter((l) => l !== "[]");
    for (const line of left(c.dump())) expect(line).toMatch(/^\[(\{"(nonce":"[^"]+","at|at)":\d+\},?)+\]$/);
    expect(await failure(openKeep(a.code, opts(c)))).toBe("unknown");
    expect(byId(await b.sync(onB))).toEqual(byId([goa, shop]));
    expect(b.status().warning).toBe("missing");
    // Minutes later even that goes.
    const v = [...c.vaults.values()].find((x) => x.alarm !== null && x.alarm < c.clock.now + 3600_000);
    if (!v) throw new Error("no tombstone alarm");
    c.clock.now += 11 * 60_000;
    await v.server.alarm();
    expect(c.dump()).toBe("");
  });

  it("a delete or a create played again after a delete brings nothing back", async () => {
    const c = cloud();
    const a = await createKeep({ ...opts(c), invite: INVITE });
    await a.sync([goa]);
    await a.forget();
    const put = c.sent.find((r) => r.method === "PUT");
    const del = c.sent.find((r) => r.method === "DELETE");
    if (!put || !del) throw new Error("no requests");
    const again = async (r: typeof put) =>
      (await c.fetch(r.url, { method: r.method, headers: r.headers, body: r.body || undefined })).status;
    expect(await again(put)).toBe(404);
    expect(await again(del)).toBe(404);
    expect(await failure(openKeep(a.code, opts(c)))).toBe("unknown");
  });

  it("deletes a keep nobody has opened for a year, and only then", async () => {
    const c = cloud();
    const a = await createKeep({ ...opts(c), invite: INVITE });
    await a.sync([goa]);
    const v = [...c.vaults.values()][0];
    if (!v) throw new Error("no vault");
    expect(v.alarm).toBeGreaterThan(c.clock.now + 364 * 24 * 3600_000);
    // Opening it again, two days on, moves the date.
    c.clock.now += 2 * 24 * 3600_000;
    await a.sync([goa]);
    expect(v.alarm).toBe(c.clock.now + 365 * 24 * 3600_000);
    c.clock.now += 200 * 24 * 3600_000;
    await v.server.alarm();
    expect(c.dump()).not.toBe("");
    c.clock.now += 166 * 24 * 3600_000;
    await v.server.alarm();
    expect(c.dump()).toBe("");
  });
});

describe("limits", () => {
  it("refuses an oversized request before reading all of it", async () => {
    const c = cloud();
    const a = await createKeep({ ...opts(c), invite: INVITE });
    const keys = await deriveKeys(a.code);
    const chunk = new Uint8Array(256 * 1024);
    let sentChunks = 0;
    const body = new ReadableStream<Uint8Array>({
      pull(ctl) {
        sentChunks++;
        if (sentChunks > 100) ctl.close();
        else ctl.enqueue(chunk);
      },
    });
    const res = await c.fetch(`${base}/api/vault/${keys.vault}/records`, {
      method: "POST",
      body,
      duplex: "half",
    } as RequestInit);
    expect(res.status).toBe(413);
    expect(sentChunks).toBeLessThan(20);
  });

  it("a full keep says so and keeps the changes on the device", async () => {
    LIMITS.records = 2;
    const c = cloud();
    const a = await createKeep({ ...opts(c), invite: INVITE });
    expect(await a.sync([goa, shop, longRun])).toEqual([goa, shop, longRun]);
    expect(a.status()).toMatchObject({ warning: "full", waiting: 3 });
    LIMITS.records = 2000;
    await a.sync([goa, shop, longRun]);
    expect(a.status()).toMatchObject({ warning: null, waiting: 0 });
  });

  it("an item too big to keep stays on the device and the rest go", async () => {
    const c = cloud();
    const a = await createKeep({ ...opts(c), invite: INVITE });
    const huge = { ...shop, id: "item-huge", title: "x".repeat(20_000) };
    expect(await a.sync([goa, huge])).toEqual([goa, huge]);
    expect(a.status()).toMatchObject({ warning: "too-big", waiting: 1 });
    const b = await openKeep(a.code, opts(c));
    expect(await b.sync([])).toEqual([goa]);
  });
});

describe("a flaky network", () => {
  it.each([7, 11, 23, 42, 99, 183, 393])(
    "never loses a change, and both devices end up the same (run %i)",
    async (start) => {
      const c = cloud();
      let seed = start;
      const rand = () => {
        seed = (seed * 1103515245 + 12345) & 0x7fffffff;
        return seed / 0x7fffffff;
      };
      // Fails before the server sees the request, or after it acted but before the answer arrives.
      let shaky = false;
      const flaky: typeof fetch = async (input, init) => {
        if (shaky && rand() < 0.35) throw new TypeError("network");
        const res = await c.fetch(input, init);
        if (shaky && rand() < 0.25) throw new TypeError("network");
        return res;
      };
      let t = 10_000_000;
      const now = () => t;
      const made = await createKeep({ ...opts(c, { now }), invite: INVITE });
      const other = await createKeep({ ...opts(c), invite: INVITE }); // someone else's keep on the same server
      await other.sync([shop]);
      const keeps = {
        a: await openKeep(made.code, opts(c, { now, fetch: flaky })),
        b: await openKeep(made.code, opts(c, { now, fetch: flaky })),
      };
      // A keep opened from a code is read first; the person's edits come after.
      await keeps.a.sync([]);
      await keeps.b.sync([]);
      shaky = true;
      const last = new Map<string, Item | null>();
      const lists = { a: [] as Item[], b: [] as Item[] };
      for (let round = 0; round < 40; round++) {
        t += 1000;
        const who = rand() < 0.5 ? "a" : "b";
        const list = lists[who];
        const id = `item-${Math.floor(rand() * 6)}`;
        const existing = list.find((i) => i.id === id);
        let next: Item[];
        if (existing && rand() < 0.25) {
          next = list.filter((i) => i.id !== id);
          last.set(id, null);
        } else {
          const item: Item = { id, of: null, title: `Want ${round}`, when: null, yes: rand() < 0.5 };
          next = existing ? list.map((i) => (i.id === id ? item : i)) : [...list, item];
          last.set(id, item);
        }
        lists[who] = await keeps[who].sync(next);
        // The newest edit is on its own device straight away, whether or not the sync got through.
        const edited = last.get(id);
        if (edited) expect(lists[who]).toContainEqual(edited);
        else expect(lists[who].find((i) => i.id === id)).toBeUndefined();
      }
      // Keep going until the flaky network has let every change through and both devices agree.
      const clean = (k: Keep) => k.status().waiting === 0 && !k.status().offline;
      for (let i = 0; i < 40; i++) {
        lists.a = await keeps.a.sync(lists.a);
        lists.b = await keeps.b.sync(lists.b);
        if (clean(keeps.a) && clean(keeps.b) && JSON.stringify(byId(lists.a)) === JSON.stringify(byId(lists.b))) break;
      }
      const want = byId([...last.values()].filter((i): i is Item => i !== null));
      expect(byId(lists.a)).toEqual(want);
      expect(byId(lists.b)).toEqual(want);
      expect(keeps.a.status().warning).toBeNull();
      expect(byId(await other.sync([shop]))).toEqual([shop]);
    },
    30_000,
  );

  it("with no network at all, sync gives back the device's items and says it is waiting", async () => {
    const c = cloud();
    const store = memoryStore();
    await createKeep({ ...opts(c, { store }), invite: INVITE });
    const offline = await resumeKeep(opts(c, { store, fetch: async () => Promise.reject(new TypeError("down")) }));
    expect(await offline?.sync([goa, shop])).toEqual([goa, shop]);
    expect(offline?.status()).toMatchObject({ offline: true, waiting: 2 });
    const back = await resumeKeep(opts(c, { store }));
    await back?.sync([goa, shop]);
    expect(back?.status()).toMatchObject({ offline: false, waiting: 0 });
  });
});
