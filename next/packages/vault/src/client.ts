// The device half of a keep. It locks items before they leave, opens what other devices wrote,
// and keeps the newest edit of each item. A change made here stays marked until the server has it.
import type { Item } from "days";
import { b64u, sha256, utf8 } from "./bytes.ts";
import { checkCode, makeCode } from "./code.ts";
import { deriveKeys, type Keys, prove, recordId } from "./keys.ts";
import { lock, type Plain, tooBig, unlock } from "./seal.ts";
import { itemOf } from "./shape.ts";
import type {
  Keep,
  KeepCode,
  KeepFailure,
  KeepOptions,
  KeepStatus,
  KeepStore,
  KeepWarning,
  LockedRecord,
} from "./types.ts";

const STORE_KEY = "jarvis-keep";
const PUSH_BATCH = 50;
const PUSH_BYTES = 1024 * 1024;
const ROUNDS = 3;
const STICKY: KeepWarning[] = ["changed-on-server", "older-copy"];

export type KeepError = Error & { kind: KeepFailure };
const fail = (kind: KeepFailure): KeepError => Object.assign(new Error(kind), { kind });
export const isKeepError = (e: unknown): e is KeepError => e instanceof Error && "kind" in e;

/** Plain words for each failure, for the screen. */
export const FAILURE_TEXT: Record<KeepFailure, string> = {
  code: "That code doesn’t add up. Check it and try again.",
  invite: "That invite code didn’t work.",
  unknown: "There’s nothing kept under that code.",
  offline: "Can’t reach the keep right now. Nothing here is lost; try again in a moment.",
  clock: "This device’s clock is far off. Set it right and try again.",
  busy: "Too many tries just now. Wait a minute and try again.",
  today: "This invite has made all the keeps it can today. Try again tomorrow.",
  server: "Something went wrong on our side. Nothing here is lost.",
  replace: "This device already keeps other weeks. Open them with their own code, or replace them here.",
};

/** Plain words for each warning, for the screen. */
export const WARNING_TEXT: Record<KeepWarning, string> = {
  "changed-on-server":
    "Something on our server didn’t match what your devices locked, so I ignored it. What’s on this device is unchanged.",
  "older-copy": "Our server showed an older copy than this device had already seen. I kept the newer one.",
  full: "Your keep is full, so the newest changes stay on this device only.",
  "too-big": "One item is too big to keep. It stays on this device.",
  missing: "This keep isn’t on the server any more. Everything is still on this device.",
  unreadable: "Something in these weeks couldn’t be read, so I left it out.",
  elsewhere: "Other weeks were opened in this browser, in another tab. Reload this page to see them.",
};

/** What this device remembers about one item. */
interface Entry {
  /** Record id. */
  r: string;
  /** Hash of the version agreed with the server, or of the local edit waiting to go. "" when gone. */
  h: string;
  /** Edit time of that version. */
  t: number;
  /** Highest write number seen or written for this record: a lower one later means a rollback. */
  n: number;
  /** Server seq of the version last seen, which the next write says it replaces. */
  s: number;
  gone?: boolean;
  /** Changed here, not yet on the server. */
  dirty?: boolean;
  /** A version from another device, handed back in result number `got`. */
  take?: Item | null;
  /** The hash the app held before `take` replaced it. */
  was?: string;
  got?: number;
}

interface State {
  v: 1;
  code: KeepCode;
  /** Highest server seq fully read. */
  seq: number;
  /** Never runs backwards, and jumps past any edit time seen from another device. */
  clock: number;
  items: Record<string, Entry>;
  /** How many results sync has handed back. */
  out?: number;
  synced: number | null;
  offline: boolean;
  warning: KeepWarning | null;
  /** The app has not yet built its list on this keep's: nothing the device holds may be sent to it as it is. */
  fresh?: true;
  /** Made on this device, or opened from a code someone else may hold too. */
  from?: "made" | "link";
}

export function memoryStore(): KeepStore {
  const m = new Map<string, string>();
  return { get: (k) => m.get(k) ?? null, set: (k, v) => void m.set(k, v), remove: (k) => void m.delete(k) };
}

/** A store over `localStorage` or anything shaped like it. */
export function localStore(s: Pick<Storage, "getItem" | "setItem" | "removeItem">): KeepStore {
  return { get: (k) => s.getItem(k), set: (k, v) => s.setItem(k, v), remove: (k) => s.removeItem(k) };
}

function canonical(v: unknown): string {
  if (Array.isArray(v)) return `[${v.map(canonical).join(",")}]`;
  if (v && typeof v === "object") {
    const o = v as Record<string, unknown>;
    return `{${Object.keys(o)
      .filter((k) => o[k] !== undefined)
      .sort()
      .map((k) => `${JSON.stringify(k)}:${canonical(o[k])}`)
      .join(",")}}`;
  }
  return JSON.stringify(v) ?? "null";
}
const digest = async (s: string): Promise<string> => b64u((await sha256(utf8(s))).slice(0, 12));
const hashOf = async (item: Item | null): Promise<string> => (item ? digest(canonical(item)) : "");

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

interface Ctx {
  keys: Keys;
  opts: KeepOptions;
  skew: number;
}

async function request(ctx: Ctx, method: string, path: string, payload?: unknown): Promise<Response> {
  const body = payload === undefined ? new Uint8Array(0) : utf8(JSON.stringify(payload));
  const now = ctx.opts.now ?? Date.now;
  const pause = ctx.opts.pause ?? 400;
  let last: KeepFailure = "offline";
  for (let attempt = 0; attempt < 3; attempt++) {
    if (attempt > 0) await sleep(pause * 2 ** (attempt - 1));
    const authorization = await prove(ctx.keys, method, path, body, now() + ctx.skew);
    let res: Response;
    try {
      res = await ctx.opts.fetch(`${ctx.opts.base ?? ""}${path}`, {
        method,
        headers: body.length ? { authorization, "content-type": "application/json" } : { authorization },
        body: body.length ? body : undefined,
      });
    } catch {
      last = "offline";
      continue;
    }
    if (res.status === 401) {
      const j = (await res.json().catch(() => ({}))) as { error?: string; now?: number };
      if (j.error === "clock" && typeof j.now === "number") {
        ctx.skew = j.now - now();
        last = "clock";
        continue;
      }
    }
    if (res.status === 429) {
      // A cap for the day won't lift in a few seconds: say so at once instead of trying again.
      const why = (await res
        .clone()
        .json()
        .catch(() => ({}))) as { error?: unknown };
      if (why.error === "today") throw fail("today");
      last = "busy";
      continue;
    }
    if (res.status >= 500) {
      last = res.status === 500 ? "server" : "offline";
      continue;
    }
    return res;
  }
  throw fail(last);
}

/** The record's contents with a well-shaped item, or null. A deletion (`item: null`) is fine. */
function wellShaped(p: Plain): Plain | null {
  if (typeof p !== "object" || p === null || typeof p.i !== "string" || !Number.isFinite(p.t)) return null;
  if (p.item === null) return { i: p.i, t: p.t, item: null };
  const item = itemOf(p.item);
  return item && item.id === p.i ? { i: p.i, t: p.t, item } : null;
}

function emptyState(code: KeepCode): State {
  return { v: 1, code, seq: 0, clock: 0, items: {}, synced: null, offline: false, warning: null };
}

async function loadState(store: KeepStore): Promise<State | null> {
  const raw = await store.get(STORE_KEY);
  if (!raw) return null;
  try {
    const s = JSON.parse(raw) as State;
    return s.v === 1 && checkCode(s.code).ok ? s : null;
  } catch {
    return null;
  }
}

/** Which keep a store belongs to now. A keep another one took over from may finish its work but never write here. */
const owners = new WeakMap<KeepStore, object>();

/** `opening`: not this device's keep yet. It becomes so, in one step, when its list has come down. */
function makeKeep(ctx: Ctx, first: State, opening?: { bring: Item[] }): Keep {
  let st = first;
  let queue: Promise<unknown> = Promise.resolve();
  const me = {};
  const { store } = ctx.opts;
  let waiting = Boolean(opening);
  const bring = opening?.bring ?? [];
  if (!waiting) owners.set(store, me);
  /** False when another keep took this store over: in this page, or in another tab. */
  const mine = async () => owners.get(store) === me && (await loadState(store))?.code === st.code;
  const save = async () => {
    if (!waiting && (await mine()) && owners.get(store) === me) await store.set(STORE_KEY, JSON.stringify(st));
  };
  const claim = async () => {
    waiting = false;
    owners.set(store, me);
    await store.set(STORE_KEY, JSON.stringify(st));
  };
  const now = ctx.opts.now ?? Date.now;
  const tick = () => {
    st.clock = Math.max(now(), st.clock + 1);
    return st.clock;
  };
  const warn = (w: KeepWarning) => {
    // A sign of a server misbehaving outranks a full keep, so it isn't hidden by one.
    if (!st.warning || !STICKY.includes(st.warning)) st.warning = w;
  };
  const delivered = () => st.out ?? 0;
  /** The last result the running call's list was built on. */
  let seenByCall = 0;
  /** The number the result being built now will have. */
  const next = () => delivered() + 1;
  const serial = <T>(fn: () => Promise<T>): Promise<T> => {
    const run = queue.then(fn, fn);
    queue = run.catch(() => {});
    return run;
  };

  async function noteLocal(input: Item[], out: Map<string, Item>, seen: number) {
    // A call made before an earlier result came back can't have been built on it, so what that result
    // brought from elsewhere is handed over again instead of being read as deleted or undone here.
    const unseen = (e: Entry) => e.take !== undefined && (e.got ?? 0) > seen;
    const present = new Set<string>();
    for (const item of input) {
      present.add(item.id);
      const h = await hashOf(item);
      const e = st.items[item.id];
      if (!e) {
        st.items[item.id] = { r: await recordId(ctx.keys, item.id), h, t: tick(), n: 0, s: 0, dirty: true };
        out.set(item.id, item);
      } else if (unseen(e) && h === e.was) {
        if (e.take) out.set(item.id, e.take);
      } else if (h === e.h && !e.gone) {
        out.set(item.id, item);
      } else {
        Object.assign(e, { h, t: tick(), dirty: true, gone: false });
        out.set(item.id, item);
      }
    }
    for (const [id, e] of Object.entries(st.items)) {
      if (present.has(id) || e.gone) continue;
      if (unseen(e)) {
        if (e.take) out.set(id, e.take);
        continue;
      }
      Object.assign(e, { h: "", t: tick(), dirty: true, gone: true });
    }
  }

  async function take(rec: LockedRecord, out: Map<string, Item>) {
    let opened: { n: number; plain: Plain };
    try {
      opened = await unlock(ctx.keys, rec.id, rec.body);
      if ((await recordId(ctx.keys, opened.plain.i)) !== rec.id) throw new Error("moved");
    } catch {
      warn("changed-on-server");
      return;
    }
    // Opened with the code, but whoever holds the code wrote it: check its shape before the app sees it.
    const plain = wellShaped(opened.plain);
    if (!plain) {
      warn("unreadable");
      return;
    }
    const { n } = opened;
    st.clock = Math.max(st.clock, plain.t);
    const h = await hashOf(plain.item);
    const e = st.items[plain.i];
    if (!e) {
      st.items[plain.i] = {
        r: rec.id,
        h,
        t: plain.t,
        n,
        s: rec.seq,
        gone: !plain.item,
        take: plain.item,
        was: "",
        got: next(),
      };
      if (plain.item) out.set(plain.i, plain.item);
      return;
    }
    if (n < e.n) {
      // The server holds an older write than one this device saw. Put the newer one back.
      warn("older-copy");
      e.s = rec.seq;
      e.dirty = true;
      return;
    }
    e.s = rec.seq;
    e.n = n;
    const remoteWins = plain.t > e.t || (plain.t === e.t && h > e.h);
    if (remoteWins) {
      // If this call was made before the last arrival was handed over, the app still holds what it had before.
      const was = e.take !== undefined && (e.got ?? 0) > seenByCall ? e.was : e.h;
      Object.assign(e, { h, t: plain.t, gone: !plain.item, dirty: false, take: plain.item, was, got: next() });
      if (plain.item) out.set(plain.i, plain.item);
      else out.delete(plain.i);
    } else if (plain.t === e.t && h === e.h) {
      e.dirty = false; // the server already has exactly this, e.g. a write whose answer was lost
    } else {
      e.dirty = true; // this device's version is newer, so it goes up again
    }
  }

  async function pull(out: Map<string, Item>) {
    let restarted = false;
    for (;;) {
      const res = await request(ctx, "GET", `/api/vault/${ctx.keys.vault}/records?since=${st.seq}`);
      if (res.status === 404) throw fail("unknown");
      if (!res.ok) throw fail("server");
      const page = (await res.json()) as { records: LockedRecord[]; seq: number; more: boolean };
      if (page.seq < st.seq && !restarted) {
        // The whole keep went back in time. Read it all again so every newer write is put back.
        warn("older-copy");
        st.seq = 0;
        restarted = true;
        continue;
      }
      for (const rec of page.records) {
        await take(rec, out);
        st.seq = Math.max(st.seq, rec.seq);
      }
      if (!page.more) st.seq = Math.max(st.seq, page.seq);
      await save();
      if (!page.more) return;
    }
  }

  /** Returns true when some write was refused because another device got there first. */
  async function push(out: Map<string, Item>): Promise<boolean> {
    const ids = Object.keys(st.items).filter((id) => st.items[id]?.dirty);
    let batch: { id: string; gone: boolean; body: string; base: number; item: string; n: number }[] = [];
    let bytes = 0;
    let clash = false;
    const send = async () => {
      if (batch.length === 0) return;
      const res = await request(ctx, "POST", `/api/vault/${ctx.keys.vault}/records`, {
        records: batch.map(({ id, gone, body, base }) => ({ id, gone, body, base })),
      });
      if (res.status === 413) {
        warn("full");
        batch = [];
        return;
      }
      if (res.status === 404) throw fail("unknown");
      if (!res.ok) throw fail("server");
      const answer = (await res.json()) as { done: { id: string; seq: number }[]; conflicts: string[] };
      const byRecord = new Map(batch.map((b) => [b.id, b]));
      for (const d of answer.done) {
        const b = byRecord.get(d.id);
        const e = b && st.items[b.item];
        if (!b || !e) continue;
        Object.assign(e, { s: d.seq, n: b.n, dirty: false });
        st.seq = st.seq === d.seq - 1 ? d.seq : st.seq; // skip re-reading our own write when nothing came between
      }
      if (answer.conflicts.length) clash = true;
      batch = [];
      bytes = 0;
      await save();
    };
    for (const id of ids) {
      const e = st.items[id] as Entry;
      const item = e.gone ? null : (out.get(id) ?? null);
      if (!e.gone && !item) continue;
      const n = e.n + 1;
      let body: string;
      try {
        body = await lock(ctx.keys, e.r, n, { i: id, t: e.t, item });
      } catch (err) {
        if (tooBig(err)) {
          warn("too-big");
          continue;
        }
        throw err;
      }
      if (batch.length >= PUSH_BATCH || bytes + body.length > PUSH_BYTES) await send();
      batch.push({ id: e.r, gone: !item, body, base: e.s, item: id, n });
      bytes += body.length;
    }
    await send();
    return clash;
  }

  /** The app has been handed this keep's own list, so what it gives back was built on it. */
  let joined = !st.fresh;

  async function run(given: Item[], seen: number, after: boolean): Promise<Item[]> {
    if (!waiting && !(await mine())) {
      st.warning = "elsewhere";
      return given;
    }
    // Until the app was handed the keep's own list, what the device holds belongs somewhere else. Only what the
    // person chose to bring goes; that holds for queued calls too. Nothing missing from the list was deleted here.
    const joining = st.fresh && !after;
    const input = joining ? bring : given;
    if (joining) seen = -1;
    if (after) delete st.fresh;
    seenByCall = seen;
    if (st.warning && !STICKY.includes(st.warning)) st.warning = null;
    const out = new Map<string, Item>();
    await noteLocal(input, out, seen);
    await save();
    let pulled = false;
    try {
      for (let round = 0; round < ROUNDS; round++) {
        await pull(out);
        pulled = true;
        if (!(await push(out))) break;
      }
      st.offline = false;
      st.synced = now();
    } catch (e) {
      if (isKeepError(e) && e.kind === "unknown") st.warning = "missing";
      else st.offline = true;
    }
    st.out = next();
    if (pulled) {
      // From here on this device follows this keep. Before this line nothing about it was stored.
      if (waiting) await claim();
      joined = true;
    }
    await save();
    return [...out.values()];
  }

  return {
    get code() {
      return st.code;
    },
    get from() {
      return st.from;
    },
    sync: (items) => {
      const seen = delivered();
      const after = joined;
      return serial(() => run(items, seen, after));
    },
    forget: () =>
      serial(async () => {
        const res = await request(ctx, "DELETE", `/api/vault/${ctx.keys.vault}`);
        if (!res.ok && res.status !== 404) throw fail("server");
        if (!waiting && (await mine())) await store.remove(STORE_KEY);
        st = emptyState(st.code);
      }),
    clearWarning() {
      st.warning = null;
      void save();
    },
    status(): KeepStatus {
      return {
        synced: st.synced,
        waiting: Object.values(st.items).filter((e) => e.dirty).length,
        offline: st.offline,
        warning: st.warning,
        joining: !joined,
      };
    },
  };
}

/** Make a new keep. A code is made on this device unless one is given. Needs an invite. */
export async function createKeep(opts: KeepOptions & { code?: KeepCode; invite: string }): Promise<Keep> {
  const checked = opts.code ? checkCode(opts.code) : { ok: true as const, code: makeCode() };
  if (!checked.ok) throw fail("code");
  const ctx: Ctx = { keys: await deriveKeys(checked.code), opts, skew: 0 };
  const res = await request(ctx, "PUT", `/api/vault/${ctx.keys.vault}`, {
    key: ctx.keys.publicKey,
    invite: opts.invite,
  });
  if (res.status === 403) throw fail("invite");
  if (!res.ok) throw fail(res.status === 404 ? "unknown" : "server");
  const st: State = { ...emptyState(checked.code), from: "made" };
  await opts.store.set(STORE_KEY, JSON.stringify(st));
  return makeKeep(ctx, st);
}

export interface OpenOptions extends KeepOptions {
  /** Replace a different keep this device already has. Without it, opening another keep is refused ("replace"). */
  replace?: boolean;
  /**
   * Items from this device to join to the keep, which everyone holding its code will then see. Only these go:
   * without `bring`, the first sync sends nothing from this device, whatever list it is given.
   */
  bring?: Item[];
}

/**
 * Open a keep made on another device. The first sync brings everything down, and sends only `bring`. Nothing about
 * this device changes until that sync has the keep's list (`status().joining` turns false): a page closed or a
 * network lost before then leaves the device as it was, its own keep included.
 */
export async function openKeep(code: string, opts: OpenOptions): Promise<Keep> {
  const checked = checkCode(code);
  if (!checked.ok) throw fail("code");
  const had = await loadState(opts.store);
  // Another keep's code would be lost from this device: refuse before anything is sent.
  if (had && had.code !== checked.code && !opts.replace) throw fail("replace");
  const ctx: Ctx = { keys: await deriveKeys(checked.code), opts, skew: 0 };
  // Asking to make it without an invite: an existing keep says yes, a missing one says no.
  const res = await request(ctx, "PUT", `/api/vault/${ctx.keys.vault}`, { key: ctx.keys.publicKey });
  if (res.status === 403 || res.status === 404) throw fail("unknown");
  if (!res.ok) throw fail("server");
  const from = had?.code === checked.code ? had.from : "link";
  return makeKeep(ctx, joinAfresh(checked.code, from), { bring: opts.bring ?? [] });
}

/** What a keep holds, read without joining it: nothing is stored on this device and nothing from it is sent. */
export type Peek = { ok: true; items: Item[]; changedAt: number | null } | { ok: false; failure: KeepFailure };

/**
 * Look inside a keep before deciding anything, so the person can see whose weeks these are. Reads every record with
 * the code and opens them here. `changedAt` is the newest edit time, ms since epoch, or null when it holds nothing.
 */
export async function peekKeep(
  code: string,
  opts: Pick<KeepOptions, "fetch" | "base" | "now" | "pause">,
): Promise<Peek> {
  const checked = checkCode(code);
  if (!checked.ok) return { ok: false, failure: "code" };
  try {
    // A store that is never written: peeking keeps nothing.
    const ctx: Ctx = { keys: await deriveKeys(checked.code), opts: { ...opts, store: memoryStore() }, skew: 0 };
    const byItem = new Map<string, { t: number; item: Item | null }>();
    let since = 0;
    for (let page = 0; page < 100; page++) {
      const res = await request(ctx, "GET", `/api/vault/${ctx.keys.vault}/records?since=${since}`);
      if (res.status === 404) return { ok: false, failure: "unknown" };
      if (!res.ok) return { ok: false, failure: "server" };
      const got = (await res.json()) as { records: LockedRecord[]; seq: number; more: boolean };
      for (const rec of got.records) {
        since = Math.max(since, rec.seq);
        try {
          const opened = await unlock(ctx.keys, rec.id, rec.body);
          if ((await recordId(ctx.keys, opened.plain.i)) !== rec.id) continue;
          // Not an item this app can show: left out, like a record that doesn't open.
          const plain = wellShaped(opened.plain);
          if (!plain) continue;
          const had = byItem.get(plain.i);
          if (!had || plain.t >= had.t) byItem.set(plain.i, { t: plain.t, item: plain.item });
        } catch {
          // A record that doesn't open is not shown: it isn't what the code's holder wrote.
        }
      }
      if (!got.more) break;
    }
    const kept = [...byItem.values()];
    const items = kept.flatMap((k) => (k.item ? [k.item] : []));
    return { ok: true, items, changedAt: kept.length ? Math.max(...kept.map((k) => k.t)) : null };
  } catch (e) {
    return { ok: false, failure: isKeepError(e) ? e.kind : "offline" };
  }
}

const joinAfresh = (code: KeepCode, from: State["from"]): State => ({ ...emptyState(code), fresh: true, from });

/**
 * The keep this device already has, without touching the network. Null when there is none.
 *
 * `builtOn`: the code of the keep the app's saved list came from, or null when from none. The list and the keep are
 * stored apart, so a page closed at the wrong moment, or a second tab, can leave a list that belongs to other weeks.
 * Such a list is never sent: the keep is joined afresh, and the next sync only brings its own list down.
 */
export async function resumeKeep(opts: KeepOptions, builtOn?: KeepCode | null): Promise<Keep | null> {
  let st = await loadState(opts.store);
  if (!st) return null;
  // Made here and never synced: the list on this device is exactly what it was made for.
  const justMade = st.synced === null && st.from === "made";
  const strange = builtOn === undefined ? st.fresh : builtOn !== st.code && !justMade;
  if (strange) {
    st = joinAfresh(st.code, st.from);
    await opts.store.set(STORE_KEY, JSON.stringify(st));
  } else delete st.fresh;
  return makeKeep({ keys: await deriveKeys(st.code), opts, skew: 0 }, st);
}
