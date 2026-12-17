// The whole app: one screen of weeks with one box to say anything. First visit: Meera's weeks, an example, with
// Goa to put on a weekend and "Start mine" always in sight. Coming back opens the person's own weeks, with the one
// thing worth knowing about the next two weeks, when there is one.
//
// Everything the person has lives in one record in IndexedDB (saved.ts). Every change goes through `change`,
// which keeps the step before it for Undo. Mail, files and shared text are read here and never sent.
import { accept, type Day, type Item, iso, layOut, merge, monday, num, spanOf, tryYes, type Verdict } from "days";
import type { Fact, Letter, Unread } from "mail";
import { Component, type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  codeToLink,
  createKeep,
  FAILURE_TEXT,
  isKeepError,
  type Keep,
  type KeepFailure,
  type KeepOptions,
  openKeep,
  peekKeep,
  resumeKeep,
  WARNING_TEXT,
} from "vault";
import { connect, disconnect, type Finished, granted, isGoogleError, token } from "../google/auth.ts";
import { Button } from "../ui/Button.tsx";
import { Chip } from "../ui/Chip.tsx";
import { hueOf } from "../ui/hue.ts";
import { isPurchase, rangeFor } from "../weeks/cost.ts";
import { meera } from "../weeks/demo.ts";
import { type Tried, WeeksScreen } from "../weeks/WeeksScreen.tsx";
import { cash, dayWords, midSentence, ruleWords, setCurrency, tidyTitle, whenWords } from "../weeks/words.ts";
import {
  type Answer,
  type Arrived,
  ArrivedPanel,
  GooglePanel,
  type Import,
  ImportPanel,
  type Unsure,
} from "./Bring.tsx";
import { keepStore, persist, take, wipe } from "./db.ts";
import { Flight, type FlightPlan } from "./Flight.tsx";
import { KeepPanel, type KeepView } from "./Keep.tsx";
import { LeavesPanel, SentCopy } from "./Leaves.tsx";
import { costs, isMoney, rebase, sniff, withHues, withoutDate, worthKnowing } from "./logic.ts";
import { MoneyAsk } from "./MoneyAsk.tsx";
import { guessCurrency, missingFigure, readAmount } from "./money.ts";
import { Say } from "./Say.tsx";
import { BringPanel, WantStep, WhenPanel } from "./Start.tsx";
import { copyOf, load, type Outcome, readCopy, type Saved, type Sent, save } from "./saved.ts";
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

/** Why a keep link or code didn't open, in plain words. A link to a deleted keep says so. */
const keepFailure = (f: KeepFailure, fromLink: boolean): string =>
  !fromLink
    ? FAILURE_TEXT[f]
    : f === "unknown"
      ? "There’s no keep under this link. It may have been deleted."
      : f === "code"
        ? "This link is damaged: part of it is missing or changed. Ask for it again, or type the code."
        : FAILURE_TEXT[f];

/** What was understood from one typed thing, with its day: "Wedding in Kochi, Sat 23 Jan." */
function understood(it: Item): string {
  const price = typeof it.amount === "number" ? cash(Math.abs(it.amount)) : null;
  if (Array.isArray(it.amount)) return `${it.title}, ${cash(it.amount[0])} to ${cash(it.amount[1])} a week.`;
  if (it.have) return `${it.title}, ${price} today.`;
  if (isPurchase(it)) return `${it.title}, ${price}. Tap it to see what the money says.`;
  if (!it.when) return it.yes ? `${it.title}: when?` : `${it.title} waits below. Put it on a weekend to try it.`;
  const when = ("rule" in it.when ? ruleWords(it) : whenWords(it)).replace(/^(The|Every|Once|No) /, (w) =>
    w.toLowerCase(),
  );
  const said = `${[it.title, price, when].filter(Boolean).join(", ")}.`;
  // Money has no block of its own: say where it shows instead.
  return isMoney(it) ? `${said} It counts when a yes has a price.` : said;
}

/** Up to three things understood, then how many more. */
function understoodAll(list: string[]): string {
  if (list.length <= 3) return list.join(" ");
  return `${list.slice(0, 3).join(" ")} And ${list.length - 3} more.`;
}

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
  return (
    <Guard today={boot.today}>
      <Life boot={boot} initial={saved} />
    </Guard>
  );
}

/**
 * If the page breaks (something unreadable in a keep, a bug), the person can still save a copy of what this browser
 * holds and delete everything. Nothing about the error is sent or logged anywhere.
 */
class Guard extends Component<{ today: Day; children: ReactNode }, { broke: boolean }> {
  override state = { broke: false };
  static getDerivedStateFromError() {
    return { broke: true };
  }
  override render() {
    return this.state.broke ? <Broken today={this.props.today} /> : this.props.children;
  }
}

function Broken({ today }: { today: Day }) {
  const [sure, setSure] = useState(false);
  const [busy, setBusy] = useState(false);
  const [words, setWords] = useState<string | null>(null);
  const saveCopy = async () => {
    const s = await load();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(copyOf(s));
    a.download = `jarvis-weeks-${today}.json`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  };
  const deleteAll = async () => {
    setBusy(true);
    const k = await resumeKeep({ fetch: (...a) => fetch(...a), store: keepStore() }).catch(() => null);
    if (k) {
      try {
        await k.forget();
      } catch {
        setBusy(false);
        setWords("I couldn’t reach our server, so the kept copy is still there. Nothing was deleted.");
        return;
      }
    }
    if (!(await wipe())) {
      setBusy(false);
      setWords(
        "Jarvis is open in another tab, so this browser’s copy couldn’t be deleted yet. Close it and try again.",
      );
      return;
    }
    location.replace("/");
  };
  return (
    <main className="broken">
      <h1 className="ws-who">Something on this page broke</h1>
      <p>Your weeks are still in this browser. Reload to try again, or save a copy first.</p>
      <div className="j-row">
        <Button look="solid" onClick={() => location.reload()}>
          Reload
        </Button>
        <Button onClick={() => void saveCopy()}>Save a copy</Button>
      </div>
      {words && <p role="alert">{words}</p>}
      {sure ? (
        <div className="delete-sure" role="alertdialog" aria-labelledby="broken-delete">
          <p id="broken-delete">
            <b>Delete your weeks from this browser, and any kept copy? This can’t be undone.</b>
          </p>
          <div className="j-row">
            <Button look="solid" className="delete-yes" disabled={busy} onClick={() => void deleteAll()}>
              {busy ? "Deleting…" : "Delete everything"}
            </Button>
            <Button onClick={() => setSure(false)}>Keep it</Button>
          </div>
        </div>
      ) : (
        <Button look="quiet" className="delete-ask" onClick={() => setSure(true)}>
          Delete everything
        </Button>
      )}
    </main>
  );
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
  /** What was being weighed at each step of history, so undoing a change made during a try keeps the try. */
  const weighing = useRef<Item[][]>([]);
  const queueNow = useRef<Item[]>([]);
  queueNow.current = s.queue ?? [];
  const remember = useCallback((base: Item[]) => {
    history.current = [...history.current.slice(1 - UNDO_DEPTH), base];
    weighing.current = [...weighing.current.slice(1 - UNDO_DEPTH), queueNow.current];
  }, []);
  const forgetHistory = useCallback(() => {
    history.current = [];
    weighing.current = [];
  }, []);
  const [note, setNote] = useState<string | null>(null);
  const [canUndo, setCanUndo] = useState(false);

  const setItems = useCallback((next: Item[]) => {
    itemsRef.current = next;
    if (modeRef.current === "own") setS((p) => ({ ...p, items: next }));
    else setSample(next);
  }, []);
  const change = useCallback(
    (next: Item[], said: string) => {
      remember(itemsRef.current);
      setCanUndo(true);
      setItems(next);
      setNote(said);
    },
    [setItems, remember],
  );
  const undo = useCallback(() => {
    const prev = history.current.pop();
    if (!prev) return;
    const was = weighing.current.pop() ?? [];
    setItems(prev);
    // A try that came or went with the change goes with its undoing; a try that was open, untouched, while a
    // figure changed under it stays open.
    const same = (q: Item[]) => q.length === was.length && q.every((it, i) => it.id === was[i]?.id);
    setS((p) => (p.queue?.length && !same(p.queue) ? { ...p, queue: [] } : p));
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

  // Save the record a moment after it changes. Sample weeks are Meera's and are never saved. Once "Delete
  // everything" has started, nothing is saved again: a save still waiting would bring the weeks back.
  const deleting = useRef(false);
  const saveTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  useEffect(() => {
    if (deleting.current) return;
    saveTimer.current = setTimeout(() => {
      if (!deleting.current) void save(s);
    }, 150);
    return () => clearTimeout(saveTimer.current);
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
  /** Claude can really be asked: the server offers it and this device has an invite. */
  const claude = config.claude && Boolean(s.invite);

  // --- starting ----------------------------------------------------------------------------------------
  const [seen, setSeen] = useState(false);
  const [panel, setPanel] = useState<Panel>(null);
  /** The thing waiting for "When?". Kept in the record, so a reload asks again. */
  const asking = s.asking ?? null;
  const setAsking = useCallback((id: string | null, unread = false) => {
    setS((p) => ({ ...p, asking: id ? { id, unread } : null }));
  }, []);
  /** Typed things being weighed before they join the weeks. Kept in the record, so a reload weighs them again. */
  const queue = s.queue ?? [];
  const setQueue = useCallback((f: (q: Item[]) => Item[]) => setS((p) => ({ ...p, queue: f(p.queue ?? []) })), []);
  const onTried = useCallback((t: Tried | null) => {
    if (modeRef.current === "own") setS((p) => ({ ...p, tried: t }));
  }, []);
  const [verdict, setVerdict] = useState<Verdict | null>(null);
  const [fresh, setFresh] = useState<ReadonlySet<string>>(new Set());
  const [fill, setFill] = useState<{ text: string; n: number } | null>(null);
  const [noMoney, setNoMoney] = useState(false);
  const sayInput = useRef<HTMLInputElement>(null);

  const startOwn = useCallback(
    (keepItems: Item[] = []) => {
      forgetHistory();
      setCanUndo(false);
      setNote(null);
      setVerdict(null);
      setS((p) => ({
        ...p,
        mode: "own",
        items: keepItems,
        step: keepItems.length ? null : "want",
        queue: [],
        tried: null,
        asking: null,
      }));
      itemsRef.current = keepItems;
      modeRef.current = "own";
    },
    [forgetHistory],
  );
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

  /** Typed things get their colours, and places and names said the way they're written ("Trip to Coorg"). */
  const prepare = useCallback(
    (list: Item[]) =>
      withHues(
        list.map((i) => (!i.basis || i.basis.kind === "said" ? { ...i, title: tidyTitle(i.title) } : i)),
        itemsRef.current,
      ),
    [],
  );

  /**
   * A reading the person said yes to. Decided things go in; maybes and anything with a cost are tried first; a price
   * with no day waits in the tray. Whatever happens, the line at the top says what was understood, so nothing
   * typed ever goes in unseen.
   */
  const takeReading = (prepared: Item[], from: Map<string, DOMRect>, currency?: string) => {
    let next = [...items];
    const tryFirst: Item[] = [];
    const said: string[] = [];
    let money = 0;
    let ask: string | null = null;
    for (const raw of prepared) {
      // Buying something is a choice to weigh: it waits in the tray with its price until it is tapped.
      const it = isPurchase(raw) ? { ...raw, yes: false } : raw;
      if (isMoney(it)) {
        next.push(it);
        said.push(understood(it));
        money++;
        continue;
      }
      if (!it.when) {
        next.push(it);
        said.push(understood(it));
        if (it.yes) ask ??= it.id;
        continue;
      }
      if (spanOf(it)) {
        if (!it.yes) {
          // A maybe with days: it waits in the tray, and is tried on its own days at once.
          next.push(it);
          tryFirst.push(it);
          said.push(`Trying ${midSentence(understood(it))}`);
          continue;
        }
        const v = tryYes(next, it, range);
        if (costs(v)) {
          tryFirst.push(it);
          said.push(`Trying ${midSentence(understood(it))}`);
          continue;
        }
        next = accept(next, v);
        said.push(understood(it));
        continue;
      }
      next.push(it);
      said.push(understood(it));
    }
    change(next, said.length ? understoodAll(said) : "Nothing new.");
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
      currency: p.currency ?? (currency && money ? currency : undefined),
    }));
    if (currency && money && !s.currency) setCurrency(currency);
  };

  /** The device couldn't read it and Claude can't be asked: the words go in as they are, and "When?" is asked. */
  const byHand = (text: string, unread: boolean) => {
    const title = tidyTitle(text.charAt(0).toUpperCase() + text.slice(1)).slice(0, 80);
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
    change([...items, it], unread ? "I couldn’t read that one." : `${title}: when?`);
    setAsking(it.id, unread);
    setS((p) => ({ ...p, step: p.step === "want" ? "else" : p.step }));
  };

  /** What left for Claude, recorded the moment it leaves, and what came of it once the answer is in. */
  const sentOut = useCallback((x: Sent) => setS((p) => ({ ...p, sent: [...p.sent, x] })), []);
  const sentBack = useCallback(
    (at: number, outcome: Outcome, ids: string[]) =>
      setS((p) => ({ ...p, sent: p.sent.map((x) => (x.at === at ? { ...x, outcome, ids } : x)) })),
    [],
  );

  const proposal = queue[0] ?? null;
  const onProposal = (yes: boolean) => {
    const it = queue[0];
    setQueue((q) => q.slice(1));
    if (!it || yes) return;
    // Not now: a decided thing waits in the tray as a maybe, to try on another weekend.
    if (!items.some((i) => i.id === it.id)) change([...items, { ...it, yes: false }], `${it.title} waits below.`);
  };

  const askingItem = asking ? items.find((i) => i.id === asking.id) : undefined;
  const onDay = (day: Day) => {
    const it = askingItem;
    setAsking(null);
    if (!it) return;
    // Words that couldn't be read keep their day in the title; the day is now on the weeks, so it goes.
    const dated: Item = { ...it, title: asking?.unread ? withoutDate(it.title) : it.title, when: { from: day } };
    const v = tryYes(items, dated, range);
    if (costs(v)) {
      setQueue((q) => [dated, ...q]);
      setNote(`Trying ${midSentence(dated.title)}, ${dayWords(day)}.`);
    } else {
      const next = items.map((i) => (i.id === it.id ? dated : i));
      change(next, `${dated.title}, ${dayWords(day)}.`);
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
        kept={kept}
        onFigure={(item, currency) => {
          change([...items, item], understood(item));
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
  const reads = useRef<{
    facts: Fact[];
    base: Item[];
    looked: number;
    unread: Unread[];
    answered: Set<string>;
  } | null>(null);
  const qKey = (q: Unsure) => `${q.fact.ref}|${q.why}`;

  /** Read on the device, a step at a time, so things land in the weeks as they're found. */
  const land = async (pre: Fact[], letters: Letter[], from: "google" | "file", events: number, why?: string) => {
    const { readMail, toItems } = await import("mail");
    const base = itemsRef.current;
    const total = letters.length || pre.length;
    const steps = Math.max(1, Math.min(10, total));
    let facts = [...pre];
    let shown = new Set(base.map((i) => i.id));
    /** Mails that said anything at all: the honest "told me something". */
    let told = 0;
    /** Mails that looked like money or a booking and said nothing that could be read. */
    const unread: Unread[] = [];
    for (let k = 1; k <= steps; k++) {
      const a = Math.floor(((k - 1) * letters.length) / steps);
      const b = Math.floor((k * letters.length) / steps);
      for (const l of letters.slice(a, b)) {
        const said = readMail([l]);
        if (said.facts.length) told++;
        facts = facts.concat(said.facts);
        unread.push(...said.unread);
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
    const found = toItems(facts, { today, items: base, looked: letters.length, unread });
    const next = merge(base, found.items);
    remember(base);
    setCanUndo(true);
    setItems(next);
    const added = next.length - base.length;
    setNote(added ? `Brought in ${added} thing${added === 1 ? "" : "s"}.` : "Nothing new to bring in.");
    reads.current = { facts, base, looked: letters.length, unread: found.unread, answered: new Set() };
    const known = new Set(base.map((i) => i.id));
    setImp({
      phase: "done",
      from,
      looked: letters.length,
      used: told,
      events,
      added,
      items: next.filter((i) => !known.has(i.id)),
      unread: found.unread,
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
    const found = toItems(facts, { today, items: base, looked: r.looked, unread: r.unread });
    const next = merge(merge(base, found.items), extra);
    reads.current = { ...r, facts, base };
    setItems(next);
    const known = new Set(r.base.map((i) => i.id));
    setImp((p) =>
      p?.phase === "done"
        ? {
            ...p,
            added: next.length - r.base.length,
            items: next.filter((i) => !known.has(i.id)),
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

  /** Files read on the device into facts and letters. Nothing is added here. */
  const readFiles = async (files: File[]) => {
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
    return { facts, letters, events, why };
  };

  /** Files the person picked with our own button: read and added. */
  const importFiles = async (files: File[]) => {
    if (!files.length) return;
    if (!own) startOwn();
    setPanel(null);
    setImp({ phase: "read", from: "file", read: 0, total: files.length, found: 0 });
    const r = await readFiles(files);
    await land(r.facts, r.letters, "file", r.events, r.why);
  };

  /**
   * Files that arrived from outside: shared from another app, or dropped on the page. Any page can try to send
   * something here, so they are read on the device and shown, and wait for "Add it".
   */
  const [arrived, setArrived] = useState<Arrived | null>(null);
  const offerFiles = async (files: File[], how: Arrived["how"], text?: string) => {
    if (!files.length && !text) return;
    const r = await readFiles(files);
    const { readMail, toItems } = await import("mail");
    const facts = [...r.facts, ...readMail(r.letters).facts];
    const base = own ? itemsRef.current : [];
    const found = toItems(facts, { today, items: base, looked: r.letters.length });
    const known = new Set(base.map((i) => i.id));
    const fresh = merge(base, found.items).filter((i) => !known.has(i.id));
    setArrived({ how, text, names: files.map((f) => f.name), items: fresh, ...r });
  };
  /** The person chose what arrived: files are read into the weeks, shared words go into the box to read. */
  const addArrived = async () => {
    const a = arrived;
    setArrived(null);
    if (!a) return;
    if (!own) startOwn();
    if (a.text) setFill({ text: a.text, n: Date.now() });
    if (!a.items.length) return;
    setImp({ phase: "read", from: "file", read: 0, total: a.names.length, found: 0 });
    await land(a.facts, a.letters, "file", a.events, a.why);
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
      void offerFiles([...e.dataTransfer.files], "dropped");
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
    const joining = k.status().joining;
    try {
      const base = itemsRef.current;
      const got = await k.sync(base);
      const { warning, joining: still } = k.status();
      // Another keep was opened meanwhile: this answer belongs to weeks that are no longer on screen. And weeks that
      // haven't come down yet have nothing to show.
      if (keep.current === k && !still && warning !== "elsewhere") {
        const now = itemsRef.current;
        const had = new Set(base.map((i) => i.id));
        // Weeks joined afresh replace what was here, which belonged to others. Only what was added since comes along.
        const next = joining ? [...got, ...now.filter((i) => !had.has(i.id))] : rebase(base, now, got);
        const changed = JSON.stringify(next) !== JSON.stringify(now);
        if (changed) itemsRef.current = next;
        if (joining) modeRef.current = "own";
        setS((p) =>
          changed || joining || p.follows !== k.code
            ? { ...p, items: next, follows: k.code, ...(joining ? { mode: "own" as const, step: null } : {}) }
            : p,
        );
        if (joining) setNote("Your kept weeks are here.");
      } else if (keep.current === k && warning === "elsewhere") setNote(WARNING_TEXT.elsewhere);
    } finally {
      syncing.current = false;
      // Fresh "in step" words, but never over a question or an answer on screen (a link being looked at).
      const k2 = keep.current;
      if (k2)
        setKeepView((v) =>
          v.kind === "look" || v.kind === "failed" || v.kind === "busy"
            ? v
            : { kind: "on", code: k2.code, link: codeToLink(k2.code, location.origin), status: k2.status() },
        );
    }
    if (again.current) {
      again.current = false;
      void syncNow();
    }
  }, []);

  /**
   * A keep link or a typed code: look inside first, without joining or storing anything, and ask whether these
   * are the person's weeks. Nothing on this device goes with them unless the person chooses it there.
   */
  const look = useCallback(
    async (code: string, fromLink: boolean) => {
      setPanel("keep");
      if (keep.current?.code === code) {
        showKeep();
        return;
      }
      setKeepView({ kind: "busy", words: "Looking inside…" });
      const peek = await peekKeep(code, { fetch: (...a) => fetch(...a) });
      if (!peek.ok) {
        setKeepView({ kind: "failed", words: keepFailure(peek.failure, fromLink) });
        return;
      }
      const wants = peek.items.filter((i) => i.of == null || !peek.items.some((w) => w.id === i.of));
      setKeepView({
        kind: "look",
        code,
        things: wants.length,
        titles: wants.slice(0, 3).map((i) => i.title.slice(0, 60)),
        changedAt: peek.changedAt,
        mine: modeRef.current === "own" ? itemsRef.current.length : 0,
        own: keep.current && keep.current.status().warning !== "missing" ? keep.current.code : null,
      });
    },
    [showKeep],
  );

  /** The person said these are theirs. `bring`: this device's own things join them, for the code's holders to see. */
  const openCode = async (code: string, bring: boolean) => {
    setKeepView({ kind: "busy", words: "Opening your weeks…" });
    try {
      const mine = bring && modeRef.current === "own" ? itemsRef.current : [];
      const k = await openKeep(code, { ...keepOpts, replace: true, bring: mine });
      const got = await k.sync(mine);
      // The weeks didn't come down: nothing here has changed, this device's own keep included.
      if (k.status().joining) {
        setKeepView({ kind: "failed", words: FAILURE_TEXT.offline });
        return;
      }
      // Only now does this device follow the new keep: nothing on screen before this can be sent to it.
      keep.current = k;
      forgetHistory();
      setCanUndo(false);
      itemsRef.current = got;
      modeRef.current = "own";
      setS((p) => ({
        ...p,
        mode: "own",
        items: got,
        step: null,
        kept: true,
        keptFrom: k.from ?? "link",
        follows: k.code,
        queue: [],
        tried: null,
        asking: null,
      }));
      setNote("Your kept weeks are here.");
      showKeep();
      setPanel(null);
    } catch (e) {
      setKeepView({ kind: "failed", words: isKeepError(e) ? FAILURE_TEXT[e.kind] : FAILURE_TEXT.server });
    }
  };

  const makeKeep = async () => {
    if (!s.invite) return;
    setKeepView({ kind: "busy", words: "Locking your weeks…" });
    try {
      keep.current = await createKeep({ ...keepOpts, invite: s.invite });
      setS((p) => ({ ...p, kept: true, keptFrom: "made", follows: keep.current?.code }));
      await syncNow();
      showKeep();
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
      // A list saved before lists said which keep they follow is taken at its word that it is kept.
      const builtOn = initial.follows ?? (initial.kept ? undefined : null);
      const k = await resumeKeep(keepOpts, builtOn).catch(() => null);
      if (k) {
        keep.current = k;
        // One fact, read from the keep itself: this device follows one, and how it came by it.
        setS((p) => ({ ...p, kept: true, keptFrom: k.from ?? p.keptFrom }));
        showKeep();
        void syncNow();
      }
      // A link never opens weeks by itself: it shows what is in them and asks.
      if (boot.keepCode) void look(boot.keepCode, true);
      if (boot.google) {
        if (initial.mode !== "own") startOwn(initial.items);
        if (boot.google.ok) void runGoogle();
        else setImp({ phase: "failed", words: boot.google.words, again: true });
      }
      // Something shared may have been sent by a page, not the person: it changes nothing (not the weeks, not the
      // box, not which weeks are open). It is shown, says so, and waits for the person to choose it.
      if (boot.shared) {
        const got = await take<{ text?: string; waiting?: { name: string; text: string }[] }>("shared").catch(
          () => undefined,
        );
        if (got) {
          const text = typeof got.text === "string" ? got.text.replace(/\s+/g, " ").trim().slice(0, 600) : "";
          const files = (got.waiting ?? []).map((f) => new File([f.text], f.name));
          if (text || files.length) void offerFiles(files, "shared", text || undefined);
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
    // From here on nothing is saved or synced again, and the save that was waiting is dropped.
    deleting.current = true;
    clearTimeout(saveTimer.current);
    keep.current = null;
    disconnect();
    const gone = await wipe();
    if (!gone)
      return "Jarvis is open in another tab, so this browser’s copy couldn’t be deleted yet. Close it and try again.";
    location.replace("/");
    return null;
  };

  // --- the screen ----------------------------------------------------------------------------------------
  const sayId = "say-label";
  const tray = items.filter((i) => !i.yes && i.of == null && !i.have);
  const kept = Boolean(s.kept && keep.current && keep.current.status().warning !== "missing");
  /** The one thing worth knowing about the next two weeks, said quietly when nothing else is being said. */
  const worth = useMemo(() => (own ? worthKnowing(items, range) : null), [own, items, range]);

  // Panels that can open on any screen, even Meera's: a keep link, files from outside.
  let shownPanel: ReactNode = null;
  if (arrived)
    shownPanel = <ArrivedPanel arrived={arrived} onAdd={() => void addArrived()} onNot={() => setArrived(null)} />;
  else if (panel === "keep" && (own || keepView.kind !== "off"))
    shownPanel = (
      <KeepPanel
        view={keepView}
        canMake={Boolean(s.invite)}
        onMake={makeKeep}
        onLook={(code) => void look(code, false)}
        onOpen={(code, bring) => void openCode(code, bring)}
        onSaveCopy={saveCopy}
        onClose={() => {
          setPanel(null);
          if (keep.current) showKeep();
          else setKeepView({ kind: "off" });
        }}
        onClearWarning={() => {
          keep.current?.clearWarning();
          showKeep();
        }}
      />
    );
  let showSay = own;
  /** "What else is coming?" keeps what waits (a coffee machine, a trip with no day) in sight under it. */
  let trayToo = false;
  if (own && !shownPanel) {
    if (askingItem)
      shownPanel = (
        <WhenPanel
          item={askingItem}
          today={today}
          unread={asking?.unread}
          onRename={(title) =>
            change(
              items.map((i) => (i.id === askingItem.id ? { ...i, title } : i)),
              `Renamed to ${title}.`,
            )
          }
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
          onMyself={(u) => {
            closeImport();
            setFill({ text: `${u.from} ${u.about === "booking" ? "booking " : ""}`, n: Date.now() });
          }}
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
          kept={kept}
          onGo={() => config.google && connect({ clientId: config.google, wants: ["mail", "calendar"] })}
          onBack={() => setPanel(null)}
        />
      );
    else if (panel === "bring" || s.step === "else") {
      trayToo = true;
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
    } else if (s.step === "want")
      shownPanel = <WantStep today={today} headingId={sayId} onExample={(text) => setFill({ text, n: Date.now() })} />;
  }
  if (askingItem || imp || arrived || panel === "google" || panel === "keep" || panel === "leaves") showSay = false;
  if (verdict) showSay = false;

  const cover =
    own && panel === "leaves" ? (
      <LeavesPanel
        sent={s.sent}
        brought={s.brought}
        kept={kept}
        keptFrom={s.keptFrom}
        claude={claude}
        amounts={items.some((i) => i.amount != null)}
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
      : "Weighing something? Say it with “maybe”, and see what it takes."
    : tray.some((t) => t.id === "goa")
      ? "Meera wants to go to Goa. Put it on a weekend."
      : "That’s the idea: see what a yes takes, before you answer.";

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
          onRead={(reading, prepared, from) =>
            takeReading(prepared, from, reading.proposed.find((p) => p.currency)?.currency)
          }
          onByHand={(text) => byHand(text, !claude)}
          onSent={sentOut}
          onAnswer={sentBack}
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
  ) : null;

  const line = note ?? worth;
  return (
    <>
      <WeeksScreen
        items={items}
        onItems={change}
        today={today}
        label={own ? "Your weeks" : "Meera’s weeks, an example"}
        editTries={own}
        top={
          <div className="top">
            <div className="top-who">
              {!own && <p className="top-example">An example</p>}
              <h1 className="ws-who">{own ? "Your weeks" : "Meera’s weeks"}</h1>
              {!own && <p className="top-sub">Meera is made up. Try one yes on her weeks, then start yours.</p>}
            </div>
            {own ? (
              <Button
                look="quiet"
                className="top-leaves"
                aria-pressed={panel === "leaves"}
                onClick={() => setPanel(panel === "leaves" ? null : "leaves")}
              >
                What leaves this device
              </Button>
            ) : (
              <Button
                look={seen ? "solid" : "plain"}
                className="top-start"
                onClick={() => {
                  startOwn();
                  setTimeout(() => sayInput.current?.focus(), 50);
                }}
              >
                Start mine
              </Button>
            )}
            <div className="top-note" aria-live="polite" data-quiet={note ? undefined : true}>
              {line && <span key={line}>{line}</span>}
              {note && canUndo && <Chip onClick={undo}>Undo</Chip>}
            </div>
          </div>
        }
        prompt={prompt}
        panel={shownPanel}
        panelWithTray={trayToo}
        cover={cover}
        foot={foot}
        proposal={own ? proposal : null}
        onProposal={onProposal}
        onVerdict={onVerdict}
        tryExtra={tryExtra}
        wantExtra={wantExtra}
        onDay={askingItem ? onDay : null}
        fresh={fresh}
        landing={landing}
        initialTried={own ? (s.tried ?? null) : null}
        onTried={onTried}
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
