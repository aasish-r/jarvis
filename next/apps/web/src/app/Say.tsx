// The one box to say anything. It reads on the device as you type, and shows what it read. When the device
// can't read it and Claude can really be asked, it shows the exact copy that would go, with private words
// covered; the person can cover or uncover any word, and nothing leaves until they press "Ask Claude". When
// Claude can't be asked, nothing is shown that can't be sent: the words go in by hand.
import { type Day, type Item, layOut, type Range } from "days";
import { type FormEvent, Fragment, type Ref, useEffect, useMemo, useRef, useState } from "react";
import { hide, type ReadError, type Reading, read, readHere } from "reading";
import { blockClass } from "../ui/Block.tsx";
import { Button } from "../ui/Button.tsx";
import { hueOf } from "../ui/hue.ts";
import { cash, dayWords, ruleWords, whenWords } from "../weeks/words.ts";
import { CoveredText } from "./Leaves.tsx";
import type { Outcome, Sent } from "./saved.ts";

export interface SayProps {
  today: Day;
  /** The person's items, so "long runs till the race" can find its race. */
  items: Item[];
  range: Range;
  /** Claude can really be asked from here: the server offers it and this device has an invite. */
  claude: boolean;
  invite?: string;
  /** Gives new wants their colours, the same way for the preview and for keeping. */
  prepare: (items: Item[]) => Item[];
  /** A reading the person said yes to. `from` is where each item's block sits in the box, to fly into the weeks. */
  onRead: (reading: Reading, prepared: Item[], from: Map<string, DOMRect>) => void;
  /** Claude can't help or the person would rather: put these words in the weeks as they are. */
  onByHand: (text: string) => void;
  /** The copy is leaving for Claude, right now. Called before any answer, so a failed send is still listed. */
  onSent: (sent: Sent) => void;
  /** What came of it, for the copy that left at `at`. */
  onAnswer: (at: number, outcome: Outcome, ids: string[]) => void;
  /** Put this text in the box (an example tapped, a message shared in). `n` makes the same text refill. */
  fill?: { text: string; n: number } | null;
  placeholder?: string;
  /** The heading that names this box, when one is on screen. */
  labelledBy?: string;
  inputRef?: Ref<HTMLInputElement>;
}

const ERROR_WORDS: Record<ReadError, string> = {
  code: "That invite didn’t work, so nothing was sent.",
  limit: "That’s all the asking for today. Place it yourself, or try again tomorrow.",
  blocked: "Something private was still showing, so I didn’t send it. Cover it and try again.",
  long: "That’s too long to send. Try it in a shorter sentence.",
  unavailable: "Claude didn’t answer. Nothing was kept. Try again, or place it yourself.",
  unreadable: "Claude’s answer didn’t make sense, so I didn’t use it.",
};

const WHY_WORDS = {
  name: "name",
  place: "place",
  amount: "amount",
  number: "number",
  contact: "contact",
  secret: "code", // pragma: allowlist secret
  you: "covered",
} as const;
/** Covered for good: these never leave readable, whatever is tapped. */
const ALWAYS = new Set(["amount", "number", "contact", "secret"]);

const bare = (w: string) => w.replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, "");

/** One line under a block in the preview: when, and the amount for money. Promises only what then happens. */
function detail(it: Item): string {
  if (Array.isArray(it.amount)) return `${cash(it.amount[0])} to ${cash(it.amount[1])} a week`;
  const money = typeof it.amount === "number" ? cash(Math.abs(it.amount)) : "";
  if (it.have) return `${money} today`;
  // A price with no day, and a maybe with no day, wait in the tray; only a decided thing with no day is asked.
  const bought = it.of == null && it.when == null && it.hours === 0 && typeof it.amount === "number" && it.amount < 0;
  const when = it.when
    ? "rule" in it.when
      ? ruleWords(it)
      : whenWords(it)
    : bought
      ? "no day: it waits below"
      : it.yes
        ? "When? I’ll ask"
        : "a maybe: it waits below";
  return [money, when].filter(Boolean).join(", ");
}

/** What came of a send, from the answer. A refusal by our own server means Claude never saw it. */
const outcomeOf = (e: ReadError): Outcome => (e === "unreadable" ? "unused" : e === "unavailable" ? "lost" : "stopped");

export function Say(props: SayProps) {
  const { today, items, range, claude, invite, prepare, onRead, onByHand, onSent, onAnswer, fill, placeholder } = props;
  const { labelledBy } = props;
  const [text, setText] = useState("");
  const [copy, setCopy] = useState(false);
  const [hidden, setHidden] = useState<string[]>([]);
  const [shown, setShown] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [exact, setExact] = useState(false);
  const own = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!fill) return;
    setText(fill.text);
    setCopy(false);
    setError(null);
    const el = own.current;
    if (el) {
      el.focus({ preventScroll: true });
      requestAnimationFrame(() => el.setSelectionRange(el.value.length, el.value.length));
    }
  }, [fill]);

  // Read on the device as the person types. Nothing here touches the network.
  const reading = useMemo(() => {
    const t = text.trim();
    return t.length >= 3 ? readHere(t, { today, items }) : null;
  }, [text, today, items]);
  const prepared = useMemo(() => (reading ? prepare(reading.proposed.map((p) => p.item)) : []), [reading, prepare]);
  /** The first block of each new item, so it can fly from these words into the weeks. */
  const fly = useMemo(() => {
    const out = new Map<string, string>();
    if (!prepared.length) return out;
    const ids = new Set(prepared.map((i) => i.id));
    for (const p of layOut([...items, ...prepared.map((i) => ({ ...i, yes: true }))], range).pieces)
      if (ids.has(p.item.id) && !out.has(p.item.id)) out.set(p.item.id, p.key);
    return out;
  }, [prepared, items, range]);

  const masked = useMemo(
    () => (copy ? hide(text.trim(), items, { hidden, shown }) : null),
    [copy, text, items, hidden, shown],
  );

  const reset = () => {
    setText("");
    setCopy(false);
    setHidden([]);
    setShown([]);
    setError(null);
    setExact(false);
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!text.trim()) return;
    if (reading) {
      const from = new Map<string, DOMRect>();
      for (const el of document.querySelectorAll<HTMLElement>(".say-read [data-fly]"))
        from.set(el.dataset.fly as string, el.getBoundingClientRect());
      onRead(reading, prepared, from);
      reset();
      return;
    }
    // Only a copy that can really be sent is shown. Otherwise the words go in as they are, to place by hand.
    if (claude && navigator.onLine) setCopy(true);
    else {
      onByHand(text.trim());
      reset();
    }
  };

  const send = async () => {
    if (busy || !masked) return;
    setBusy(true);
    setError(null);
    const t = text.trim();
    const at = Date.now();
    let left = false;
    // Recorded at the moment it leaves, whatever comes back: "What leaves this device" lists every send.
    const leave: typeof fetch = (input, init) => {
      left = true;
      onSent({
        at,
        on: today,
        outcome: "waiting",
        segments: masked.segments.map(({ text: s, hidden: h, why }) => ({
          text: s,
          hidden: h,
          ...(why ? { why } : {}),
        })),
        wants: masked.body.wants.map((w) => w.title),
        ids: [],
      });
      return fetch(input, init);
    };
    const res = await read(t, { today, items }, { send: true, code: invite, hidden, shown, fetch: leave });
    setBusy(false);
    if (res.kind !== "read") {
      const e = res.kind === "error" ? res.error : "unavailable";
      if (left) onAnswer(at, outcomeOf(e), []);
      setError(ERROR_WORDS[e]);
      return;
    }
    const got = prepare(res.reading.proposed.map((p) => p.item));
    if (left)
      onAnswer(
        at,
        got.length ? "used" : "nothing",
        got.map((i) => i.id),
      );
    if (!got.length) {
      setError("Claude found nothing to put in your weeks there.");
      return;
    }
    onRead(res.reading, got, new Map());
    reset();
  };

  const toggle = (word: string, cover: boolean, why?: string) => {
    const w = bare(word);
    if (!w) return;
    const low = w.toLowerCase();
    if (cover) {
      setShown((s) => s.filter((x) => x.toLowerCase() !== low));
      setHidden((h) => [...h, w]);
    } else if (why === "you") setHidden((h) => h.filter((x) => x.toLowerCase() !== low));
    else setShown((s) => [...s, w]);
  };

  // The copy is what matters now: bring it into view in a sheet that may be scrolled elsewhere.
  const copyRef = useRef<HTMLElement>(null);
  useEffect(() => {
    if (copy) copyRef.current?.scrollIntoView({ block: "nearest" });
  }, [copy]);

  // Escape leaves the copy and goes back to the words.
  useEffect(() => {
    if (!copy) return;
    const esc = (e: globalThis.KeyboardEvent) => {
      if (e.key === "Escape") setCopy(false);
    };
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [copy]);

  return (
    <div className="say">
      {!copy && reading && prepared.length > 0 && (
        <div className="say-read" aria-live="polite">
          <ul>
            {prepared.map((it) => {
              const key = fly.get(it.id);
              const money = it.amount != null && (it.hours === 0 || it.have || Array.isArray(it.amount));
              const want = it.of ? (prepared.find((w) => w.id === it.of) ?? items.find((w) => w.id === it.of)) : it;
              return (
                <li key={it.id}>
                  <span
                    data-fly={key ? it.id : undefined}
                    className={blockClass({ hue: money ? undefined : hueOf(want), size: "s" })}
                  >
                    <span className="j-block__label">{it.title}</span>
                  </span>
                  <span className="say-when">{detail(it)}</span>
                </li>
              );
            })}
          </ul>
          <p className="say-here">Read on this device. Nothing has left it.</p>
        </div>
      )}
      {copy && masked && (
        <section className="say-copy" aria-labelledby="say-copy-head" ref={copyRef}>
          <h3 id="say-copy-head" className="say-copy__head">
            Claude can help. This is all it would see, with today’s date:
          </h3>
          <p className="say-copy__text">
            {masked.segments.map((s, i) => {
              if (s.hidden) {
                const why = s.why ?? "you";
                const fixed = ALWAYS.has(why);
                return (
                  <button
                    // biome-ignore lint/suspicious/noArrayIndexKey: segments are positional
                    key={i}
                    type="button"
                    className="say-cover"
                    aria-pressed="true"
                    aria-disabled={fixed || undefined}
                    aria-label={`${s.real ?? ""}, covered as ${WHY_WORDS[why]}.${fixed ? " Always covered." : " Tap to uncover."}`}
                    onClick={() => !fixed && toggle(s.real ?? "", false, why)}
                  >
                    {WHY_WORDS[why]}
                  </button>
                );
              }
              return s.text.split(/(\s+)/).map((w, j) =>
                /^\s*$/.test(w) || !bare(w) ? (
                  // biome-ignore lint/suspicious/noArrayIndexKey: words are positional
                  <span key={`${i}.${j}`}>{w}</span>
                ) : (
                  <button
                    // biome-ignore lint/suspicious/noArrayIndexKey: words are positional
                    key={`${i}.${j}`}
                    type="button"
                    className="say-word"
                    aria-pressed="false"
                    aria-label={`${w}. Tap to cover.`}
                    onClick={() => toggle(w, true)}
                  >
                    {w}
                  </button>
                ),
              );
            })}
          </p>
          <p className="try-quiet">Tap a word to cover it.</p>
          <p className="try-quiet say-with">
            {`With it go today’s date, ${dayWords(today)}`}
            {masked.body.wants.length > 0 ? ", and the names of things you want: " : "."}
            {masked.body.wants.map((w, i) => (
              <Fragment key={w.id}>
                {i > 0 && ", "}
                <CoveredText text={w.title} />
              </Fragment>
            ))}
            {masked.body.wants.length > 0 && "."}
          </p>
          <Button look="quiet" className="say-exact" aria-expanded={exact} onClick={() => setExact((x) => !x)}>
            {exact ? "Hide the exact copy" : "Show the exact copy"}
          </Button>
          {exact && (
            <pre className="say-raw">
              {[`today: ${today}`, masked.body.text, ...masked.body.wants.map((w) => `want: ${w.title}`)].join("\n")}
            </pre>
          )}
          {error && (
            <p className="say-error" role="alert">
              {error}
            </p>
          )}
          <div className="j-sheet__actions">
            <Button look="solid" wide onClick={send} disabled={busy} aria-busy={busy}>
              {busy ? "Asking Claude…" : "Ask Claude"}
            </Button>
            <Button
              onClick={() => {
                onByHand(text.trim());
                reset();
              }}
            >
              Place it myself
            </Button>
          </div>
          <Button look="quiet" onClick={() => setCopy(false)}>
            Change the words
          </Button>
        </section>
      )}
      <form className="say-form" onSubmit={submit}>
        <input
          ref={(el) => {
            own.current = el;
            const r = props.inputRef;
            if (typeof r === "function") r(el);
            else if (r) (r as { current: HTMLInputElement | null }).current = el;
          }}
          className="say-input"
          value={text}
          onChange={(e) => {
            setText(e.currentTarget.value);
            if (copy) setCopy(false);
            setError(null);
          }}
          placeholder={placeholder ?? "Say anything coming up"}
          aria-label={labelledBy ? undefined : (placeholder ?? "Say anything coming up")}
          aria-labelledby={labelledBy}
          autoComplete="off"
          enterKeyHint="done"
          maxLength={600}
        />
        <Button type="submit" look="solid" className="say-go" disabled={!text.trim() || copy} aria-label="Add">
          <svg viewBox="0 0 20 20" width="20" height="20" aria-hidden="true">
            <path d="M4 10h11M10 4l6 6-6 6" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" />
          </svg>
        </Button>
      </form>
    </div>
  );
}
