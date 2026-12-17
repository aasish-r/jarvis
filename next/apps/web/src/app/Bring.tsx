// Bringing things in from Google or a file: two or three true lines before leaving, honest progress while the
// device reads, a plain count after, and anything unsure asked one question at a time.
import type { Day, Item } from "days";
import type { Fact, Found, Letter, Unread } from "mail";
import { type FormEvent, useState } from "react";
import { blockClass } from "../ui/Block.tsx";
import { Button } from "../ui/Button.tsx";
import { Field } from "../ui/Field.tsx";
import { hueOf } from "../ui/hue.ts";
import { Sheet } from "../ui/Sheet.tsx";
import { cash, dayWords, ruleWords, short, spanWords, whenWords } from "../weeks/words.ts";
import { isMoney } from "./logic.ts";

export function GooglePanel({ kept, onGo, onBack }: { kept?: boolean; onGo: () => void; onBack: () => void }) {
  return (
    <Sheet title="Before you go to Google">
      <ul className="truths">
        <li>Your mail and calendar go from Google straight to this browser.</li>
        <li>Our server never sees them. Claude never sees them.</li>
        <li>
          {kept
            ? "Only facts are kept, like a booking’s days or a bill’s amount, locked with your weeks. Never the messages."
            : "Only facts are kept, like a booking’s days or a bill’s amount, on this device. Never the messages."}
        </li>
      </ul>
      <p className="try-quiet">
        Google will warn that Jarvis isn’t verified yet. It’s new, and still being tested with a few people.
      </p>
      <div className="j-sheet__actions">
        <Button look="solid" wide onClick={onGo}>
          Go to Google
        </Button>
        <Button onClick={onBack}>Not now</Button>
      </div>
    </Sheet>
  );
}

export type Unsure = Found["unsure"][number];

export type Import =
  | { phase: "fetch"; read: number; total: number }
  | { phase: "read"; from: "google" | "file"; read: number; total: number; found: number }
  | {
      phase: "done";
      from: "google" | "file";
      looked: number;
      used: number;
      events: number;
      added: number;
      /** What was brought in that wasn't there before, to say in plain groups. */
      items: Item[];
      /** Mails that looked like money or a booking and couldn't be read. */
      unread: Unread[];
      unsure: Unsure[];
      why?: string;
    }
  | { phase: "failed"; words: string; again: boolean };

export type Answer = { kind: "yes" | "no" | "skip" } | { kind: "day"; day: Day } | { kind: "amount"; amount: string };

/** One fact in a few words, so a question says what it is about. */
export function factWords(f: Fact): string {
  switch (f.kind) {
    case "balance":
      return `${f.account}: ${cash(f.amount)}`;
    case "spent":
      return `${cash(Math.abs(f.amount))} ${f.amount < 0 ? "back from" : "to"} ${f.where}`;
    case "income":
      return `${cash(f.amount)} from ${f.from}`;
    case "due":
      return `${f.what}: ${cash(f.amount)} on ${short(f.due)}`;
    case "paid":
      return `${f.what} paid: ${cash(f.amount)}`;
    case "booking":
      return `${f.title}, ${spanWords(f.from, f.to)}${f.amount ? `, ${cash(f.amount)}` : ""}`;
    case "event":
      return `${f.title}, ${spanWords(f.from, f.to)}`;
  }
}

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

export function ImportPanel({
  state,
  today,
  onAnswer,
  onDone,
  onAgain,
  onMyself,
}: {
  state: Import;
  today: Day;
  onAnswer: (q: Unsure, a: Answer) => void;
  onDone: () => void;
  onAgain: () => void;
  /** "Add it myself" for a mail that couldn't be read: say it in the box. */
  onMyself: (u: Unread) => void;
}) {
  if (state.phase === "failed")
    return (
      <Sheet title="That didn’t work">
        <p role="alert">{state.words}</p>
        <div className="j-sheet__actions">
          {state.again && (
            <Button look="solid" wide onClick={onAgain}>
              Try again
            </Button>
          )}
          <Button onClick={onDone}>Close</Button>
        </div>
      </Sheet>
    );

  if (state.phase === "fetch" || state.phase === "read") {
    const reading = state.phase === "read";
    const share = state.total ? Math.min(1, state.read / state.total) : 0;
    return (
      <Sheet title={reading ? "Reading on this device" : "Fetching from Google"} live>
        <div
          className="progress"
          role="progressbar"
          aria-valuemin={0}
          aria-valuemax={state.total || 1}
          aria-valuenow={state.read}
          aria-label={reading ? "Mails read" : "Mails fetched"}
        >
          <span style={{ transform: `scaleX(${share})` }} />
        </div>
        <p className="progress-words">
          {state.total
            ? `${state.read} of ${plural(state.total, reading && state.from === "file" ? "entry" : "mail", reading && state.from === "file" ? "entries" : "mails")}`
            : "Looking for mail from banks, cards and bookings…"}
          {reading && state.found > 0 ? ` · ${plural(state.found, "thing")} found so far` : ""}
        </p>
        <p className="try-quiet">
          {reading
            ? "Plans land in your weeks as they’re found. Bills and pay show when you open a week."
            : "Straight from Google to this browser. Nothing goes to our server."}
        </p>
      </Sheet>
    );
  }

  return <Done state={state} today={today} onAnswer={onAnswer} onDone={onDone} onMyself={onMyself} />;
}

/** Beside a name: "5 to 7 Feb · ₹8,440", "₹18,430 · Fri 8 Jan", "₹61,000 · the 28th of each month". */
function foundWords(it: Item): string {
  const when = it.when ? ("rule" in it.when ? ruleWords(it).replace(/^The /, "the ") : whenWords(it)) : "";
  if (typeof it.amount !== "number") return when;
  const amount = cash(Math.abs(it.amount));
  if (it.have) return `${amount} on ${short((it.when as { from: Day }).from)}`;
  return isMoney(it) ? [amount, when].filter(Boolean).join(" · ") : [when, amount].filter(Boolean).join(" · ");
}

/** What came in, in two plain groups: what is now in the weeks, and money, which shows when it matters. */
function FoundGroups({ items }: { items: Item[] }) {
  const wants = items.filter((i) => i.of == null);
  const money = wants.filter(isMoney);
  const plans = wants.filter((i) => !isMoney(i));
  const few = (list: Item[]) => {
    const shown = list.slice(0, 4);
    return (
      <ul className="found-list">
        {shown.map((i) => (
          <li key={i.id}>
            <span>{i.title}</span>
            <span className="found-when">{foundWords(i)}</span>
          </li>
        ))}
        {list.length > shown.length && <li className="try-quiet">And {list.length - shown.length} more.</li>}
      </ul>
    );
  };
  if (!plans.length && !money.length) return null;
  return (
    <div className="found">
      {plans.length > 0 && (
        <section>
          <h3>In your weeks</h3>
          {few(plans)}
        </section>
      )}
      {money.length > 0 && (
        <section>
          <h3>Money</h3>
          {few(money)}
          <p className="try-quiet">It shows when you open a week, and counts when a yes has a price.</p>
        </section>
      )}
    </div>
  );
}

/** The mails that looked like money or a booking and said nothing I could read: who, when, what it seemed. */
function UnreadList({ unread, onMyself }: { unread: Unread[]; onMyself: (u: Unread) => void }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="unread">
      <Button look="quiet" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        {`${unread.length} I couldn’t read`}
      </Button>
      {open && (
        <ul className="unread-list">
          {unread.map((u, i) => (
            // biome-ignore lint/suspicious/noArrayIndexKey: a list in the order the mails came
            <li key={i}>
              <span className="unread-what">
                <span>
                  <b>{u.from}</b>, {dayWords(u.on)}
                </span>
                <small>{u.about === "booking" ? "Looked like a booking" : "Looked like money"}</small>
              </span>
              <Button onClick={() => onMyself(u)}>Add it myself</Button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Done({
  state,
  today,
  onAnswer,
  onDone,
  onMyself,
}: {
  state: Extract<Import, { phase: "done" }>;
  today: Day;
  onAnswer: (q: Unsure, a: Answer) => void;
  onDone: () => void;
  onMyself: (u: Unread) => void;
}) {
  const [skipped, setSkipped] = useState(0);
  const q = state.unsure[skipped];
  const head =
    state.from === "google"
      ? `${plural(state.looked, "mail")} looked at, ${state.used} told me something.`
      : state.looked
        ? `${plural(state.looked, "thing")} looked at, ${state.used} told me something.`
        : state.added
          ? `${plural(state.added, "thing")} added.`
          : "Nothing I could use in that.";
  return (
    <Sheet title={head} live>
      {state.events > 0 && (
        <p className="try-quiet">And {plural(state.events, "calendar entry", "calendar entries")}.</p>
      )}
      {state.why && <p>{state.why}</p>}
      {state.added === 0 && state.from === "google" && state.used === 0 && (
        <p className="try-quiet">Nothing new for your weeks this time. That’s fine: you can say things yourself.</p>
      )}
      {!q && <FoundGroups items={state.items} />}
      {!q && state.unread.length > 0 && <UnreadList unread={state.unread} onMyself={onMyself} />}
      {q ? (
        <Question
          key={`${skipped}:${q.fact.ref}`}
          q={q}
          today={today}
          left={state.unsure.length - skipped}
          onAnswer={(a) => {
            if (a.kind === "skip") setSkipped((n) => n + 1);
            onAnswer(q, a);
          }}
        />
      ) : (
        <div className="j-sheet__actions">
          <Button look="solid" wide onClick={onDone}>
            See my weeks
          </Button>
        </div>
      )}
    </Sheet>
  );
}

function Question({
  q,
  today,
  left,
  onAnswer,
}: {
  q: Unsure;
  today: Day;
  left: number;
  onAnswer: (a: Answer) => void;
}) {
  const [value, setValue] = useState("");
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (q.ask === "day" && /^\d{4}-\d{2}-\d{2}$/.test(value)) onAnswer({ kind: "day", day: value });
    if (q.ask === "amount" && value.trim()) onAnswer({ kind: "amount", amount: value });
  };
  return (
    <form className="question" onSubmit={submit}>
      <p className="question-left">{left === 1 ? "One question" : `${left} questions`}</p>
      <p className="question-fact">{factWords(q.fact)}</p>
      <p className="question-why">{q.why}</p>
      {q.ask === "day" && (
        <Field
          label="Next time it comes"
          type="date"
          min={today}
          value={value}
          onChange={(e) => setValue(e.currentTarget.value)}
        />
      )}
      {q.ask === "amount" && (
        <Field
          label="What’s in it now"
          inputMode="decimal"
          value={value}
          onChange={(e) => setValue(e.currentTarget.value)}
        />
      )}
      <div className="j-row">
        {q.ask === "day" || q.ask === "amount" ? (
          <Button type="submit" look="solid">
            Use it
          </Button>
        ) : (
          <>
            <Button look="solid" onClick={() => onAnswer({ kind: "yes" })}>
              {q.ask === "swap" ? "Use the bank’s" : "Yes, it’s mine"}
            </Button>
            <Button onClick={() => onAnswer({ kind: "no" })}>{q.ask === "swap" ? "Keep mine" : "No"}</Button>
          </>
        )}
        <Button look="quiet" onClick={() => onAnswer({ kind: "skip" })}>
          Skip
        </Button>
      </div>
    </form>
  );
}

/** Files that came from outside (shared from another app, dropped on the page), read here and not yet added. */
export interface Arrived {
  how: "shared" | "dropped";
  /** Words shared in, shown as they are. Nothing is done with them until the person chooses. */
  text?: string;
  names: string[];
  /** What they would add, new to the weeks. */
  items: Item[];
  facts: Fact[];
  letters: Letter[];
  events: number;
  why?: string;
}

/**
 * What arrived, shown before anything joins the weeks: "Add it" or "Not now". Anything shared may have been sent by
 * a page rather than the person, so it says so, and shared words are only shown until the person chooses them.
 */
export function ArrivedPanel({ arrived: a, onAdd, onNot }: { arrived: Arrived; onAdd: () => void; onNot: () => void }) {
  const first = a.items.filter((i) => i.of == null).slice(0, 4);
  const more = a.items.filter((i) => i.of == null).length - first.length;
  const name = a.names.length === 1 ? a.names[0] : `${a.names.length} files`;
  const shared = a.how === "shared";
  const usable = first.length > 0 || Boolean(a.text);
  return (
    <Sheet
      title={shared ? (a.names.length ? `Shared with Jarvis: ${name}` : "Shared with Jarvis") : `Dropped here: ${name}`}
    >
      {shared && <p className="arrived-maybe">It may not have come from you. If you didn’t share it, tap Not now.</p>}
      {a.text && <blockquote className="arrived-text">{a.text}</blockquote>}
      {first.length > 0 && (
        <ul className="arrived">
          {first.map((it) => {
            const money = typeof it.amount === "number" && (it.hours === 0 || it.have);
            return (
              <li key={it.id}>
                <span className={blockClass({ hue: money ? undefined : hueOf(it), size: "s" })}>
                  <span className="j-block__label">{it.title}</span>
                </span>
                <span className="say-when">
                  {[
                    typeof it.amount === "number" ? cash(Math.abs(it.amount)) : "",
                    it.when ? ("rule" in it.when ? ruleWords(it) : whenWords(it)) : "",
                  ]
                    .filter(Boolean)
                    .join(", ")}
                </span>
              </li>
            );
          })}
          {more > 0 && <li className="try-quiet">And {more} more.</li>}
        </ul>
      )}
      {!first.length && a.names.length > 0 && <p>{a.why ?? "Nothing in it I could use."}</p>}
      <p className="try-quiet">
        {a.text && !first.length
          ? "Nothing happens with these words unless you use them."
          : "Read on this device. Nothing joins your weeks unless you add it."}
      </p>
      <div className="j-sheet__actions">
        {usable && (
          <Button look="solid" wide onClick={onAdd}>
            {first.length ? "Add it" : "Use these words"}
          </Button>
        )}
        <Button wide={!usable} onClick={onNot}>
          {usable ? "Not now" : "Close"}
        </Button>
      </div>
    </Sheet>
  );
}
