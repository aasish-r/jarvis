// The whole app: one screen of weeks with one box to say anything. First visit: Meera's weeks, and Goa to
// put on a weekend. After a cost has been seen: "Now yours." Coming back opens the person's own weeks.
//
// Everything the person has lives in one record in IndexedDB (saved.ts). Every change goes through `change`,
// which keeps the step before it for Undo. Mail, files and shared text are read here and never sent.
import { accept, type Day, type Item, iso, layOut, merge, monday, num, spanOf, tryYes, type Verdict } from "days";
import type { Fact, Letter } from "mail";
import { type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { Reading } from "reading";
import {
  codeToLink,
  createKeep,
  FAILURE_TEXT,
  isKeepError,
  type Keep,
  type KeepOptions,
  openKeep,
  resumeKeep,
} from "vault";
import { connect, disconnect, type Finished, granted, isGoogleError, token } from "../google/auth.ts";
import { Button } from "../ui/Button.tsx";
import { Chip } from "../ui/Chip.tsx";
import { hueOf } from "../ui/hue.ts";
import { rangeFor } from "../weeks/cost.ts";
import { meera } from "../weeks/demo.ts";
import { WeeksScreen } from "../weeks/WeeksScreen.tsx";
import { dayWords, listWords, midSentence, setCurrency } from "../weeks/words.ts";
import { type Answer, GooglePanel, type Import, ImportPanel, type Unsure } from "./Bring.tsx";
import { keepStore, persist, take, wipe } from "./db.ts";
import { Flight, type FlightPlan } from "./Flight.tsx";
import { KeepPanel, type KeepView } from "./Keep.tsx";
import { LeavesPanel, SentCopy } from "./Leaves.tsx";
import { costs, rebase, sniff, withHues } from "./logic.ts";
import { MoneyAsk } from "./MoneyAsk.tsx";
import { guessCurrency, missingFigure, readAmount } from "./money.ts";
import { type Claude, Say } from "./Say.tsx";
import { BringPanel, NowYours, WantStep, WhenPanel } from "./Start.tsx";
import { copyOf, load, readCopy, type Saved, type Sent, save } from "./saved.ts";
import "./app.css";

export interface Boot {
  today: Day;
  /** The return from Google's consent screen, if this page load is one. */
  google: Finished | null;
  /** A keep code from the link (`#keep=`), already taken out of the address. */
  keepCode: string | null;
  /** An invite code from the link (`#code=`), already taken out of the address. */
  invite: string | null;
  /** The service worker left a shared message or file for us. */
  shared: boolean;
}

interface Config {
  google: string | null;
  claude: boolean;
}

type Panel = "bring" | "google" | "keep" | "leaves" | null;

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
const UNDO_DEPTH = 50;

export function App({ boot }: { boot: Boot }) {
  const [saved, setSaved] = useState<Saved | null>(null);
  useEffect(() => {
    load().then((s) => {
      setCurrency(s.currency ?? guessCurrency());
      setSaved(boot.invite ? { ...s, invite: boot.invite } : s);
    });
  }, [boot.invite]);
  // Nothing to show until the record is read: it takes a few milliseconds, and a flash of the wrong weeks
  // would be worse than none.
  if (!saved) return null;
  return <Life boot={boot} initial={saved} />;
}

function Life({ boot, initial }: { boot: Boot; initial: Saved }) {
  const { today } = boot;
  const range = useMemo(() => rangeFor(today), [today]);
  const [s, setS] = useState<Saved>(initial);
  const [sample, setSample] = useState(() => meera(today));
  const own = s.mode === "own";
  const items = own ? s.items : sample;
  const itemsRef = useRef(items);
  itemsRef.current = items;
  /** The mode right now, for work that outlives a render (reading mail, syncing). */
  const modeRef = useRef(s.mode);
  modeRef.current = s.mode;

  // --- changes and undo --------------------------------------------------------------------------------
  const history = useRef<Item[][]>([]);
  const [note, setNote] = useState<string | null>(null);
  const [canUndo, setCanUndo] = useState(false);

  const setItems = useCallback((next: Item[]) => {
    itemsRef.current = next;
    if (modeRef.current === "own") setS((p) => ({ ...p, items: next }));
    else setSample(next);
  }, []);
  const change = useCallback(
    (next: Item[], said: string) => {
      history.current = [...history.current.slice(1 - UNDO_DEPTH), itemsRef.current];
      setCanUndo(true);
      setItems(next);
      setNote(said);
    },
    [setItems],
  );
  const undo = useCallback(() => {
    const prev = history.current.pop();
    if (!prev) return;
    setItems(prev);
    setCanUndo(history.current.length > 0);
    setNote(history.current.length ? "Undone." : "Undone. That’s as far back as it goes.");
  }, [setItems]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      if (t?.closest("input, textarea, [contenteditable]")) return;
      if ((e.ctrlKey || e.metaKey) && !e.shiftKey && e.key.toLowerCase() === "z") {
        e.preventDefault();
        undo();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [undo]);

  // Save the record a moment after it changes. Sample weeks are Meera's and are never saved.
  useEffect(() => {
    const t = setTimeout(() => void save(s), 150);
    return () => clearTimeout(t);
  }, [s]);
  useEffect(() => {
    if (s.currency) setCurrency(s.currency);
  }, [s.currency]);
  useEffect(() => {
    if (own) void persist();
  }, [own]);

  // --- what the server offers --------------------------------------------------------------------------
  const [config, setConfig] = useState<Config>({ google: null, claude: false });
  useEffect(() => {
    // Offline, there is nothing to ask; ask when the network is back.
    const ask = () => {
      if (!navigator.onLine) return;
      window.removeEventListener("online", ask);
      fetch("/api/config")
        .then((r) => (r.ok ? r.json() : null))
        .then((c: Config | null) => c && setConfig({ google: c.google || null, claude: Boolean(c.claude) }))
        .catch(() => {});
    };
    window.addEventListener("online", ask);
    ask();
    return () => window.removeEventListener("online", ask);
  }, []);
  const claude: Claude = !config.claude
    ? { ok: false, why: "Claude isn’t switched on here yet, so this can’t be sent." }
    : !s.invite
      ? { ok: false, why: "Asking Claude needs an invite link, so this can’t be sent yet." }
      : { ok: true };

  // --- starting ----------------------------------------------------------------------------------------
  const [seen, setSeen] = useState(false);
  const [panel, setPanel] = useState<Panel>(null);
  const [asking, setAsking] = useState<string | null>(null);
  const [queue, setQueue] = useState<Item[]>([]);
  const [verdict, setVerdict] = useState<Verdict | null>(null);
  const [fresh, setFresh] = useState<ReadonlySet<string>>(new Set());
  const [fill, setFill] = useState<{ text: string; n: number } | null>(null);
  const [noMoney, setNoMoney] = useState(false);
  const sayInput = useRef<HTMLInputElement>(null);

  const startOwn = useCallback((keepItems: Item[] = []) => {
    history.current = [];
    setCanUndo(false);
    setNote(null);
    setVerdict(null);
    setS((p) => ({ ...p, mode: "own", items: keepItems, step: keepItems.length ? null : "want" }));
    itemsRef.current = keepItems;
    modeRef.current = "own";
  }, []);
  const onVerdict = useCallback(
    (v: Verdict | null) => {
      setVerdict(v);
      if (v && !own) setSeen(true);
    },
    [own],
  );

  /**
   * Blocks that just arrived grow into place. With `from` (where each sat in the say box), the first block of
   * each flies there from the words instead. `also` are items being tried, not yet in `next`.
   */
  const [flights, setFlights] = useState<FlightPlan[]>([]);
  const [landing, setLanding] = useState<ReadonlySet<string>>(new Set());
  const welcome = useCallback(
    (next: Item[], ids: Set<string>, from?: Map<string, DOMRect>, also: Item[] = []) => {
      const pieces = layOut([...next, ...also.map((i) => ({ ...i, yes: true }))], range).pieces.filter((p) =>
        ids.has(p.item.id),
      );
      const first = new Map<string, string>();
      const grow = new Set<string>();
      for (const p of pieces) {
        if (from?.has(p.item.id) && !first.has(p.item.id)) first.set(p.item.id, p.key);
        else grow.add(p.key);
      }
      setFresh(grow);
      setTimeout(() => setFresh(new Set()), 1400);
      const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
      if (first.size && from && !still) {
        const byId = new Map([...next, ...also].map((i) => [i.id, i]));
        const plans: FlightPlan[] = [];
        for (const [id, key] of first) {
          const it = byId.get(id);
          const rect = from.get(id);
          if (!it || !rect) continue;
          const want = it.of ? byId.get(it.of) : it;
          plans.push({ key, from: rect, title: it.title, hue: hueOf(want) });
        }
        setFlights(plans);
        setLanding(new Set(plans.map((f) => f.key)));
        return;
      }
      const day = pieces[0]?.from;
      if (day) {
        const sat = iso(monday(num(day)) + 5);
        setTimeout(
          () =>
            document
              .querySelector(`[data-sat="${sat}"]`)
              ?.scrollIntoView({ block: "nearest", behavior: still ? "auto" : "smooth" }),
          60,
        );
      }
    },
    [range],
  );
  const landed = useCallback((key: string) => {
    setFlights((f) => f.filter((x) => x.key !== key));
    setLanding((l) => new Set([...l].filter((k) => k !== key)));
  }, []);

  const prepare = useCallback((list: Item[]) => withHues(list, itemsRef.current), []);

  /** A reading the person said yes to: decided things go in, maybes and anything with a cost are tried first. */
  const takeReading = (reading: Reading, prepared: Item[], sent: Sent | null, from: Map<string, DOMRect>) => {
    let next = [...items];
    const tryFirst: Item[] = [];
    const names: string[] = [];
    let money = 0;
    let ask: string | null = null;
    const currency = reading.proposed.find((p) => p.currency)?.currency;
    for (const it of prepared) {
      const isMoney = it.have || Array.isArray(it.amount) || (it.hours === 0 && it.amount != null);
      if (isMoney) {
        next.push(it);
        money++;
        continue;
      }
      if (!it.when) {
        next.push(it);
        names.push(it.title);
        if (it.yes) ask ??= it.id;
        continue;
      }
      if (spanOf(it)) {
        if (!it.yes) {
          // A maybe with days: it waits in the tray, and is tried on its own days at once.
          next.push(it);
          tryFirst.push(it);
          continue;
        }
        const v = tryYes(next, it, range);
        if (costs(v)) {
          tryFirst.push(it);
          continue;
        }
        next = accept(next, v);
        names.push(it.title);
        continue;
      }
      next.push(it);
      names.push(it.title);
    }
    const said = names.length
      ? `Added ${listWords(names.map(midSentence))}.`
      : money
        ? "Kept. Amounts stay on this device."
        : tryFirst.length
          ? `Trying ${midSentence(tryFirst[0]?.title ?? "")}.`
          : "Nothing new.";
    if (next.length !== items.length) change(next, said);
    welcome(
      next,
      new Set(prepared.map((i) => i.id)),
      from,
      tryFirst.filter((i) => !next.includes(i)),
    );
    if (tryFirst.length) setQueue((q) => [...q, ...tryFirst]);
    if (ask) setAsking(ask);
    setS((p) => ({
      ...p,
      step: p.step === "want" ? "else" : p.step,
      sent: sent ? [...p.sent, sent] : p.sent,
      currency: p.currency ?? (currency && money ? currency : undefined),
    }));
    if (currency && money && !s.currency) setCurrency(currency);
  };

  /** Claude can't help: the words go in as a want of their own, and "When?" is asked. */
  const byHand = (text: string) => {
    const title = (text.charAt(0).toUpperCase() + text.slice(1)).slice(0, 80);
    const it = withHues(
      [
        {
          id: crypto.randomUUID(),
          of: null,
          title,
          when: null,
          yes: true,
          basis: { kind: "said", note: "", on: today },
        },
      ],
      items,
    )[0] as Item;
    change([...items, it], `Added ${midSentence(title)}.`);
    setAsking(it.id);
    setS((p) => ({ ...p, step: p.step === "want" ? "else" : p.step }));
  };

  const proposal = queue[0] ?? null;
  const onProposal = (yes: boolean) => {
    const it = queue[0];
    setQueue((q) => q.slice(1));
    if (!it || yes) return;
    // Not now: a decided thing waits in the tray as a maybe, to try on another weekend.
    if (!items.some((i) => i.id === it.id)) change([...items, { ...it, yes: false }], `${it.title} waits below.`);
  };

  const askingItem = asking ? items.find((i) => i.id === asking) : undefined;
  const onDay = (day: Day) => {
    const it = askingItem;
    setAsking(null);
    if (!it) return;
    const dated: Item = { ...it, when: { from: day } };
    const v = tryYes(items, dated, range);
    if (costs(v)) setQueue((q) => [dated, ...q]);
    else {
      const next = items.map((i) => (i.id === it.id ? dated : i));
      change(next, `${it.title} on ${dayWords(day)}.`);
      welcome(next, new Set([it.id]));
    }
  };

  // --- money, asked for only when a price is being tried --------------------------------------------------
  const tryExtra = (v: Verdict) => {
    if (!own || noMoney || !v.money || (v.money.kind !== "unseen" && v.money.kind !== "no-usual")) return null;
    const figure = missingFigure(items, today);
    if (!figure) return null;
    return (
      <MoneyAsk
        key={figure}
        figure={figure}
        today={today}
        onFigure={(item, currency) => {
          change([...items, item], "Kept. Amounts stay on this device.");
          if (currency && !s.currency) {
            setCurrency(currency);
            setS((p) => ({ ...p, currency }));
          }
        }}
        onSkip={() => setNoMoney(true)}
      />
    );
  };

  const wantExtra = (item: Item) => {
    const sent = s.sent.find((x) => x.ids.includes(item.id));
    if (sent)
      return (
        <details className="want-sent">
          <summary>What left this device</summary>
          <SentCopy sent={sent} />
        </details>
      );
    if (item.basis?.kind === "said" && item.basis.note === "your sentence")
      return <p className="try-quiet">Read on this device. Nothing about it left.</p>;
    return null;
  };

  // --- bringing things in: Google, files, shared messages ----------------------------------------------
  const [imp, setImp] = useState<Import | null>(null);
  const reads = useRef<{ facts: Fact[]; base: Item[]; looked: number; answered: Set<string> } | null>(null);
  const qKey = (q: Unsure) => `${q.fact.ref}|${q.why}`;

  /** Read on the device, a step at a time, so things land in the weeks as they're found. */
  const land = async (pre: Fact[], letters: Letter[], from: "google" | "file", events: number, why?: string) => {
    const { readLetter, toItems } = await import("mail");
    const base = itemsRef.current;
    const total = letters.length || pre.length;
    const steps = Math.max(1, Math.min(10, total));
    let facts = [...pre];
    let shown = new Set(base.map((i) => i.id));
    /** Mails that said anything at all: the honest "told me something". */
    let told = 0;
    for (let k = 1; k <= steps; k++) {
      const a = Math.floor(((k - 1) * letters.length) / steps);
      const b = Math.floor((k * letters.length) / steps);
      for (const l of letters.slice(a, b)) {
        const said = readLetter(l);
        if (said.length) told++;
        facts = facts.concat(said);
      }
      const partial = from === "file" && !letters.length ? pre.slice(0, Math.ceil((k * pre.length) / steps)) : facts;
      const found = toItems(partial, { today, items: base, looked: letters.length });
      const next = merge(base, found.items);
      const arrived = new Set(next.filter((i) => !shown.has(i.id)).map((i) => i.id));
      shown = new Set(next.map((i) => i.id));
      setItems(next);
      if (arrived.size) welcome(next, arrived);
      setImp({ phase: "read", from, read: letters.length ? b : partial.length, total, found: found.items.length });
      await sleep(steps > 1 ? 140 : 0);
    }
    const found = toItems(facts, { today, items: base, looked: letters.length });
    const next = merge(base, found.items);
    history.current = [...history.current.slice(1 - UNDO_DEPTH), base];
    setCanUndo(true);
    setItems(next);
    const added = next.length - base.length;
    setNote(added ? `Brought in ${added} thing${added === 1 ? "" : "s"}.` : "Nothing new to bring in.");
    reads.current = { facts, base, looked: letters.length, answered: new Set() };
    setImp({
      phase: "done",
      from,
      looked: letters.length,
      used: told,
      events,
      added,
      unsure: found.unsure,
      why,
    });
    setS((p) => ({
      ...p,
      step: null,
      brought: [...p.brought, { on: today, from, looked: letters.length, used: told }],
    }));
  };

  const answer = async (q: Unsure, a: Answer) => {
    const r = reads.current;
    if (!r || a.kind === "skip") return;
    const { toItems } = await import("mail");
    r.answered.add(qKey(q));
    let { facts, base } = r;
    const extra: Item[] = [];
    if (a.kind === "no") facts = facts.filter((f) => f !== q.fact);
    if (a.kind === "yes") {
      if (q.ask === "swap") {
        // Use the bank's figure: the balance the person said goes, the bank's comes in.
        base = base.filter((i) => !(i.have && i.basis?.kind === "said"));
      } else facts = facts.map((f) => (f === q.fact ? ({ ...f, doubt: undefined } as Fact) : f));
    }
    if (a.kind === "day" && q.fact.kind === "income") {
      const at = Number(a.day.slice(8));
      extra.push({
        id: `said-pay-${q.fact.ref}`,
        of: null,
        title: q.fact.salary ? "Salary" : q.fact.from,
        when: { rule: { at: at >= 29 ? 31 : at, from: a.day } },
        hours: 0,
        yes: true,
        amount: q.fact.amount,
        basis: { kind: "said", note: "your answer", on: today },
      });
    }
    if (a.kind === "amount" && q.fact.kind === "balance") {
      const v = readAmount(a.amount)?.value;
      if (typeof v === "number")
        extra.push({
          id: `said-balance-${q.fact.account}`,
          of: null,
          title: q.fact.account,
          when: { from: today },
          hours: 0,
          yes: true,
          have: true,
          amount: v,
          basis: { kind: "said", note: "your answer", on: today, ref: `balance:${q.fact.account}` },
        });
    }
    const found = toItems(facts, { today, items: base, looked: r.looked });
    const next = merge(merge(base, found.items), extra);
    reads.current = { ...r, facts, base };
    setItems(next);
    setImp((p) =>
      p?.phase === "done"
        ? {
            ...p,
            added: next.length - r.base.length,
            unsure: found.unsure.filter((u) => !r.answered.has(qKey(u))),
          }
        : p,
    );
  };

  const closeImport = () => {
    reads.current = null;
    setImp(null);
    setPanel(null);
  };

  const runGoogle = async () => {
    const t = token();
    if (!t) {
      setImp(null);
      setPanel("google");
      return;
    }
    setPanel(null);
    setImp({ phase: "fetch", read: 0, total: 0 });
    const wants = granted();
    try {
      const [{ fetchLetters }, { fetchEvents }] = await Promise.all([
        import("../google/gmail.ts"),
        import("../google/calendar.ts"),
      ]);
      const [letters, events] = await Promise.all([
        wants.includes("mail")
          ? fetchLetters(t, { today, onProgress: (p) => setImp({ phase: "fetch", read: p.read, total: p.total }) })
          : Promise.resolve([] as Letter[]),
        wants.includes("calendar") ? fetchEvents(t, { from: today }) : Promise.resolve([] as Fact[]),
      ]);
      await land(events, letters, "google", events.length);
    } catch (e) {
      const why = isGoogleError(e) ? e.why : "failed";
      setImp({
        phase: "failed",
        again: true,
        words:
          why === "expired"
            ? "Google’s permission ran out before I finished. Connect again to carry on."
            : why === "denied"
              ? "Google said no to reading, so nothing was read."
              : "Google kept failing, so I stopped. Nothing half-read was kept.",
      });
    }
  };

  const importFiles = async (files: File[]) => {
    if (!files.length) return;
    if (!own) startOwn();
    setPanel(null);
    setImp({ phase: "read", from: "file", read: 0, total: files.length, found: 0 });
    const { readEml, readIcs, readMbox, readStatement } = await import("mail");
    const facts: Fact[] = [];
    const letters: Letter[] = [];
    let events = 0;
    let why: string | undefined;
    for (const f of files) {
      if (f.size > 40_000_000) {
        why = `${f.name} is too big to read here.`;
        continue;
      }
      const text = await f.text();
      const kind = sniff(text);
      if (kind === "ics") {
        const got = readIcs(text, { from: range.from, to: range.to, on: today, source: "calendar file" });
        events += got.length;
        facts.push(...got);
      } else if (kind === "mbox") letters.push(...readMbox(text));
      else if (kind === "eml") {
        const l = readEml(text);
        if (l) letters.push(l);
      } else {
        const r = readStatement(text, { ref: f.name });
        facts.push(...r.facts);
        if (r.why) why = r.why;
      }
    }
    await land(facts, letters, "file", events, why);
  };

  const filePick = useRef<HTMLInputElement>(null);

  // Drop a file anywhere on the page.
  const [dropping, setDropping] = useState(false);
  useEffect(() => {
    const over = (e: DragEvent) => {
      if (!e.dataTransfer?.types.includes("Files")) return;
      e.preventDefault();
      setDropping(true);
    };
    const leave = (e: DragEvent) => {
      if (e.relatedTarget == null) setDropping(false);
    };
    const drop = (e: DragEvent) => {
      if (!e.dataTransfer?.files.length) return;
      e.preventDefault();
      setDropping(false);
      void importFiles([...e.dataTransfer.files]);
    };
    window.addEventListener("dragover", over);
    window.addEventListener("dragleave", leave);
    window.addEventListener("drop", drop);
    return () => {
      window.removeEventListener("dragover", over);
      window.removeEventListener("dragleave", leave);
      window.removeEventListener("drop", drop);
    };
  });

  // --- keeping -------------------------------------------------------------------------------------------
  const keep = useRef<Keep | null>(null);
  const [keepView, setKeepView] = useState<KeepView>({ kind: "off" });
  const keepOpts = useMemo<KeepOptions>(() => ({ fetch: (...a) => fetch(...a), store: keepStore() }), []);
  const syncing = useRef(false);
  const again = useRef(false);

  const showKeep = useCallback(() => {
    const k = keep.current;
    if (k) setKeepView({ kind: "on", code: k.code, link: codeToLink(k.code, location.origin), status: k.status() });
  }, []);

  const syncNow = useCallback(async () => {
    const k = keep.current;
    // A keep that is gone stays gone: asking again only repeats the same answer. "Keep them again" starts anew.
    if (!k || k.status().warning === "missing") return;
    if (syncing.current) {
      again.current = true;
      return;
    }
    syncing.current = true;
    try {
      const base = itemsRef.current;
      const got = await k.sync(base);
      const now = itemsRef.current;
      const next = rebase(base, now, got);
      if (JSON.stringify(next) !== JSON.stringify(now)) {
        itemsRef.current = next;
        setS((p) => ({ ...p, items: next }));
      }
    } finally {
      syncing.current = false;
      showKeep();
    }
    if (again.current) {
      again.current = false;
      void syncNow();
    }
  }, [showKeep]);

  const openCode = useCallback(
    async (code: string, join: boolean) => {
      setPanel("keep");
      setKeepView({ kind: "busy", words: "Opening your weeks…" });
      try {
        const k = await openKeep(code, keepOpts);
        keep.current = k;
        const mine = join && s.mode === "own" ? itemsRef.current : [];
        const got = await k.sync(mine);
        history.current = [];
        setCanUndo(false);
        itemsRef.current = got;
        modeRef.current = "own";
        setS((p) => ({ ...p, mode: "own", items: got, step: null, kept: true }));
        setNote("Your kept weeks are here.");
        showKeep();
        setPanel(null);
      } catch (e) {
        setKeepView({ kind: "off", error: isKeepError(e) ? FAILURE_TEXT[e.kind] : FAILURE_TEXT.server });
      }
    },
    [keepOpts, s.mode, showKeep],
  );

  const makeKeep = async () => {
    if (!s.invite) return;
    setKeepView({ kind: "busy", words: "Locking your weeks…" });
    try {
      keep.current = await createKeep({ ...keepOpts, invite: s.invite });
      setS((p) => ({ ...p, kept: true }));
      await syncNow();
    } catch (e) {
      setKeepView({ kind: "off", error: isKeepError(e) ? FAILURE_TEXT[e.kind] : FAILURE_TEXT.server });
    }
  };

  // On load: the keep this device already has, a keep link, a return from Google, a shared message.
  const booted = useRef(false);
  useEffect(() => {
    if (booted.current) return;
    booted.current = true;
    void (async () => {
      const k = await resumeKeep(keepOpts).catch(() => null);
      if (k && boot.keepCode !== k.code) {
        keep.current = k;
        showKeep();
        void syncNow();
      }
      if (boot.keepCode) {
        if (k && k.code === boot.keepCode) {
          keep.current = k;
          showKeep();
          void syncNow();
        } else if (initial.mode === "own" && initial.items.length) {
          setKeepView({ kind: "join", code: boot.keepCode });
          setPanel("keep");
        } else void openCode(boot.keepCode, false);
      }
      if (boot.google) {
        if (initial.mode !== "own") startOwn(initial.items);
        if (boot.google.ok) void runGoogle();
        else setImp({ phase: "failed", words: boot.google.words, again: true });
      }
      if (boot.shared) {
        const got = await take<{ text?: string; files?: { name: string; text: string }[] }>("shared").catch(
          () => undefined,
        );
        if (got) {
          if (initial.mode !== "own") startOwn(initial.items);
          if (got.text) setFill({ text: got.text.replace(/\s+/g, " ").trim().slice(0, 600), n: Date.now() });
          if (got.files?.length) void importFiles(got.files.map((f) => new File([f.text], f.name)));
        }
      }
    })();
  });

  // Keep in step: soon after a change, when the page comes back, and now and then while it's open.
  // biome-ignore lint/correctness/useExhaustiveDependencies: a change to the items is what starts the sync
  useEffect(() => {
    if (!keep.current || !own) return;
    const t = setTimeout(() => void syncNow(), 1200);
    return () => clearTimeout(t);
  }, [s.items, own, syncNow]);
  useEffect(() => {
    const wake = () => {
      if (document.visibilityState === "visible" && keep.current) void syncNow();
    };
    document.addEventListener("visibilitychange", wake);
    window.addEventListener("online", wake);
    const t = setInterval(wake, 30_000);
    return () => {
      document.removeEventListener("visibilitychange", wake);
      window.removeEventListener("online", wake);
      clearInterval(t);
    };
  }, [syncNow]);

  // --- everything ------------------------------------------------------------------------------------------
  const saveCopy = () => {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(copyOf(s));
    a.download = `jarvis-weeks-${today}.json`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  };
  const openCopy = async (file: File) => {
    const got = readCopy(await file.text());
    if (!got) {
      setNote("That file isn’t a copy of Jarvis weeks.");
      return;
    }
    if (!own) startOwn();
    change(got.items, "Opened your copy.");
    if (got.currency) setS((p) => ({ ...p, currency: got.currency }));
    setPanel(null);
  };
  const deleteAll = async (): Promise<string | null> => {
    if (keep.current) {
      try {
        await keep.current.forget();
      } catch {
        return "I couldn’t reach our server, so the kept copy is still there. Nothing was deleted. Try again when you’re online.";
      }
    }
    disconnect();
    await wipe();
    location.replace("/");
    return null;
  };

  // --- the screen ----------------------------------------------------------------------------------------
  const sayId = "say-label";
  const tray = items.filter((i) => !i.yes && i.of == null && !i.have);
  let shownPanel: ReactNode = null;
  let showSay = own;
  if (own) {
    if (askingItem)
      shownPanel = (
        <WhenPanel
          item={askingItem}
          today={today}
          onDay={onDay}
          onNotYet={() => {
            setAsking(null);
            setNote(`${askingItem.title} waits for a day.`);
          }}
        />
      );
    else if (imp)
      shownPanel = (
        <ImportPanel
          state={imp}
          today={today}
          onAnswer={(q, a) => void answer(q, a)}
          onDone={closeImport}
          onAgain={() => {
            if (token()) void runGoogle();
            else {
              setImp(null);
              setPanel("google");
            }
          }}
        />
      );
    else if (panel === "google")
      shownPanel = (
        <GooglePanel
          onGo={() => config.google && connect({ clientId: config.google, wants: ["mail", "calendar"] })}
          onBack={() => setPanel(null)}
        />
      );
    else if (panel === "keep")
      shownPanel = (
        <KeepPanel
          view={keepView}
          canMake={Boolean(s.invite)}
          onMake={makeKeep}
          onOpen={(code) => void openCode(code, true)}
          onJoin={(yes) => {
            if (yes && keepView.kind === "join") void openCode(keepView.code, true);
            else setPanel(null);
          }}
          onClose={() => setPanel(null)}
          onClearWarning={() => {
            keep.current?.clearWarning();
            showKeep();
          }}
        />
      );
    else if (panel === "bring" || s.step === "else")
      shownPanel = (
        <BringPanel
          google={Boolean(config.google)}
          first={s.step === "else"}
          onSay={() => {
            setPanel(null);
            setS((p) => ({ ...p, step: null }));
            sayInput.current?.focus();
          }}
          onGoogle={() => setPanel("google")}
          onFile={() => filePick.current?.click()}
          onDone={() => {
            setPanel(null);
            setS((p) => ({ ...p, step: null }));
          }}
        />
      );
    else if (s.step === "want")
      shownPanel = <WantStep today={today} headingId={sayId} onExample={(text) => setFill({ text, n: Date.now() })} />;
    if (askingItem || imp || panel === "google" || panel === "keep" || panel === "leaves") showSay = false;
  }
  if (verdict) showSay = false;

  const cover =
    own && panel === "leaves" ? (
      <LeavesPanel
        sent={s.sent}
        brought={s.brought}
        kept={Boolean(s.kept && keep.current && keep.current.status().warning !== "missing")}
        items={items.length}
        onSave={saveCopy}
        onOpen={(f) => void openCopy(f)}
        onDelete={deleteAll}
        onClose={() => setPanel(null)}
      />
    ) : null;

  const prompt = own
    ? tray.length
      ? undefined
      : "Weighing something? Say it with “maybe”, and I’ll show what it would take."
    : tray.some((t) => t.id === "goa")
      ? "Meera wants to go to Goa. Put it on a weekend."
      : "That’s the idea: try a yes, and see what it takes before you answer.";

  const kept = Boolean(s.kept && keep.current && keep.current.status().warning !== "missing");
  const foot = own ? (
    <>
      {/* Always mounted, so half-typed words survive a try or a panel. */}
      <div hidden={!showSay}>
        <Say
          today={today}
          items={items}
          range={range}
          claude={claude}
          invite={s.invite}
          prepare={prepare}
          onRead={takeReading}
          onByHand={byHand}
          fill={fill}
          placeholder={s.step === "want" ? "Like: half marathon on 21 Feb" : "Say anything coming up"}
          labelledBy={s.step === "want" && !askingItem ? sayId : undefined}
          inputRef={sayInput}
        />
      </div>
      {!shownPanel && !verdict && (
        <nav className="quiet-links" aria-label="More">
          <Button look="quiet" onClick={() => setPanel("bring")}>
            Bring in more
          </Button>
          <Button
            look="quiet"
            onClick={() => {
              if (keep.current) showKeep();
              else setKeepView({ kind: "off" });
              setPanel("keep");
            }}
          >
            {kept ? "Kept" : "Keep these weeks"}
          </Button>
        </nav>
      )}
    </>
  ) : seen ? (
    <NowYours
      calm={verdict != null}
      onStart={() => {
        startOwn();
        setTimeout(() => sayInput.current?.focus(), 50);
      }}
    />
  ) : null;

  return (
    <>
      <WeeksScreen
        items={items}
        onItems={change}
        today={today}
        top={
          <div className="top">
            <div className="top-who">
              <h1 className="ws-who">{own ? "Your weeks" : "Meera’s weeks"}</h1>
              {!own && <p className="j-quiet">Meera is made up. Each colour is something she wants.</p>}
            </div>
            {own && (
              <Button
                look="quiet"
                className="top-leaves"
                aria-pressed={panel === "leaves"}
                onClick={() => setPanel(panel === "leaves" ? null : "leaves")}
              >
                What leaves this device
              </Button>
            )}
            {own && (
              <div className="top-note" aria-live="polite">
                {note && <span key={note}>{note}</span>}
                {note && canUndo && <Chip onClick={undo}>Undo</Chip>}
              </div>
            )}
          </div>
        }
        prompt={prompt}
        panel={shownPanel}
        cover={cover}
        foot={foot}
        proposal={proposal}
        onProposal={onProposal}
        onVerdict={onVerdict}
        tryExtra={tryExtra}
        wantExtra={wantExtra}
        onDay={askingItem ? onDay : null}
        fresh={fresh}
        landing={landing}
      />
      {flights.map((f) => (
        <Flight key={f.key} plan={f} onDone={landed} />
      ))}
      <input
        ref={filePick}
        type="file"
        multiple
        hidden
        accept=".ics,.csv,.tsv,.txt,.eml,.mbox,text/calendar,text/csv,message/rfc822"
        onChange={(e) => {
          const files = [...(e.currentTarget.files ?? [])];
          e.currentTarget.value = "";
          void importFiles(files);
        }}
      />
      {dropping && (
        <div className="drop-veil" aria-hidden="true">
          <p>Drop it here. It’s read on this device.</p>
        </div>
      )}
    </>
  );
}
