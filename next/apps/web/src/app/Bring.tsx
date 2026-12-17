// Bringing things in from Google or a file: two or three true lines before leaving, honest progress while the
// device reads, a plain count after, and anything unsure asked one question at a time.
import type { Day, Item } from "days";
import type { Fact, Found, Letter } from "mail";
import { type FormEvent, useState } from "react";
import { blockClass } from "../ui/Block.tsx";
import { Button } from "../ui/Button.tsx";
import { Field } from "../ui/Field.tsx";
import { hueOf } from "../ui/hue.ts";
import { Sheet } from "../ui/Sheet.tsx";
import { cash, ruleWords, short, spanWords, whenWords } from "../weeks/words.ts";

export function GooglePanel({ onGo, onBack }: { onGo: () => void; onBack: () => void }) {
  return (
    <Sheet title="Before you go to Google">
      <ul className="truths">
        <li>Your mail and calendar go from Google straight to this browser.</li>
        <li>Our server never sees them. Claude never sees them.</li>
        <li>Only facts are kept, like a booking’s days or a bill’s amount. Never the messages.</li>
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
}: {
  state: Import;
  today: Day;
  onAnswer: (q: Unsure, a: Answer) => void;
  onDone: () => void;
  onAgain: () => void;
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
            ? "Each one lands in your weeks as it’s found."
            : "Straight from Google to this browser. Nothing goes to our server."}
        </p>
      </Sheet>
    );
  }

  return <Done state={state} today={today} onAnswer={onAnswer} onDone={onDone} />;
}

function Done({
  state,
  today,
  onAnswer,
  onDone,
}: {
  state: Extract<Import, { phase: "done" }>;
  today: Day;
  onAnswer: (q: Unsure, a: Answer) => void;
  onDone: () => void;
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
  names: string[];
  /** What they would add, new to the weeks. */
  items: Item[];
  facts: Fact[];
  letters: Letter[];
  events: number;
  why?: string;
}

/** What arrived, shown before anything joins the weeks: "Add it" or "Not now". */
export function ArrivedPanel({ arrived: a, onAdd, onNot }: { arrived: Arrived; onAdd: () => void; onNot: () => void }) {
  const first = a.items.filter((i) => i.of == null).slice(0, 4);
  const more = a.items.filter((i) => i.of == null).length - first.length;
  const name = a.names.length === 1 ? a.names[0] : `${a.names.length} files`;
  return (
    <Sheet title={a.how === "shared" ? `Shared with Jarvis: ${name}` : `Dropped here: ${name}`}>
      {first.length ? (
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
      ) : (
        <p>{a.why ?? "Nothing in it I could use."}</p>
      )}
      <p className="try-quiet">Read on this device. Nothing joins your weeks unless you add it.</p>
      <div className="j-sheet__actions">
        {first.length > 0 && (
          <Button look="solid" wide onClick={onAdd}>
            Add it
          </Button>
        )}
        <Button wide={!first.length} onClick={onNot}>
          {first.length ? "Not now" : "Close"}
        </Button>
      </div>
    </Sheet>
  );
}
