// What one yes takes: the headline, the pieces that lose their place, and money only when money decides.
import type { Day, Hue, Item, MoneyPart, MoneySum, Verdict } from "days";
import { motion } from "motion/react";
import { type FormEvent, type ReactNode, type Ref, useId, useState } from "react";
import { blockClass } from "../ui/Block.tsx";
import { Button } from "../ui/Button.tsx";
import { Field } from "../ui/Field.tsx";
import { Sheet } from "../ui/Sheet.tsx";
import { readAmount } from "./amount.ts";
import { glide } from "./Weeks.tsx";
import { afterSum, basisWords, cash, headlineOf, midSentence, moneyLine, short, signed, yesWords } from "./words.ts";

export interface TrySheetProps {
  verdict: Verdict;
  /** The colour of a want, by its id. */
  hue: (want: string) => Hue;
  /** Still being carried: show what it takes, but no buttons yet. */
  live?: boolean;
  /** Today, so a price paid now can say so under a later trip. */
  today?: Day;
  onYes?: () => void;
  onNo?: () => void;
  /** Change or remove the thing being tried, instead of answering. */
  onChange?: () => void;
  /** Focus lands here after a keyboard drop. */
  yesRef?: Ref<HTMLButtonElement>;
  /** Under the money line: asking for a missing figure. */
  children?: ReactNode;
  /** What the money line is made of, part by part. */
  sum?: MoneySum | null;
  /** An item by id, so a part can be changed; "usual" finds the usual week. */
  itemOf?: (id: string) => Item | undefined;
  /** A part's amount changed, or it was removed (null). */
  onMoney?: (next: Item | null, was: Item) => void;
}

export function TrySheet(props: TrySheetProps) {
  const { verdict: v, hue, live, today, onYes, onNo, onChange, yesRef, children, sum, itemOf, onMoney } = props;
  const [open, setOpen] = useState(false);
  const barId = useId();
  // A price with no day: the headline already is what the money says.
  const bare = v.trying.when == null;
  // Short: the figure is how far below zero it goes by its lowest day, which can be after the day it runs out.
  const said = sum && sum.money.kind === "short" ? shortLine(sum) : moneyLine(v.money);
  // A trip paid for today in another month's weeks: say when the money goes, so the month makes sense.
  const paidNow =
    v.pays &&
    v.pays === today &&
    v.pays.slice(0, 7) !== (v.weeks.pieces.find((p) => p.item.id === v.trying.id)?.from ?? v.pays).slice(0, 7);
  const line = bare ? (said ? "How it adds up" : null) : said && paidNow ? `Paid today. ${said}` : said;
  const hasDetail = sum != null && sum.parts.length > 0;

  return (
    <Sheet
      title={headlineOf(v)}
      actions={
        live ? undefined : (
          <>
            <Button look="solid" wide onClick={onYes} ref={yesRef}>
              {yesWords(v)}
            </Button>
            <Button onClick={onNo}>No</Button>
          </>
        )
      }
    >
      {v.lost.length > 0 && (
        <div className="try-lost">
          {v.lost.map((p) => (
            <motion.div
              key={p.key}
              layoutId={p.key}
              transition={{ layout: glide }}
              className={blockClass({ hue: hue(p.want), look: "lost", size: "s" })}
              aria-label={`${p.item.title} on ${short(p.was)} loses its place`}
            >
              <span className="j-block__label">{p.item.title}</span>
              {p.item.hours ? <span className="j-block__aside">{p.item.hours} h</span> : null}
            </motion.div>
          ))}
        </div>
      )}
      {v.squeezed?.map((s) => (
        <p key={`${s.item.id}@${s.week}`} className="try-quiet">
          {`Week of ${short(s.week)} has room for ${s.room === 0 ? "no" : s.room} ${s.item.title.toLowerCase()}${s.room === 1 ? "" : "s"}.`}
        </p>
      ))}
      {line &&
        (hasDetail ? (
          <Button
            look="quiet"
            className="try-money"
            aria-expanded={open}
            aria-controls={barId}
            onClick={() => setOpen((o) => !o)}
          >
            {line}
          </Button>
        ) : bare ? null : (
          <p className="try-quiet">{line}</p>
        ))}
      {open && sum && (
        <div id={barId}>
          <AddsUp sum={sum} tryingId={v.trying.id} itemOf={itemOf} onMoney={onMoney} />
        </div>
      )}
      {children}
      {onChange && !live && (
        <Button look="quiet" className="try-change" onClick={onChange}>
          Change or remove
        </Button>
      )}
    </Sheet>
  );
}

/** The day the money is lowest: the last day a part counts. */
const lowest = (sum: MoneySum): Day =>
  sum.parts
    .map((p) => p.day)
    .sort()
    .at(-1) ?? "";
const shortLine = (sum: MoneySum): string => `${cash(-sum.figure)} short by ${short(lowest(sum))}`;

/** What each part of the money is, in a few words: where it came from, and when it counts. */
function partFrom(part: MoneyPart, item: Item | undefined, tryingId: string): string {
  if (part.kind === "try" || part.id === tryingId) return `This yes, paid ${short(part.day)}`;
  if (part.kind === "usual") return `Everyday spending to ${short(part.day)}, at the low end of a usual week`;
  const from = basisWords(item?.basis);
  if (part.kind === "balance") return from;
  return [short(part.day), from === "You put this here." ? "" : from].filter(Boolean).join(" · ");
}

/**
 * How the money line adds up: exactly the parts it counted, each with where it came from, and their sum, which is
 * the figure on the line. A tap on a part changes its amount or removes it, and the line follows at once.
 */
export function AddsUp({
  sum,
  tryingId,
  itemOf,
  onMoney,
}: {
  sum: MoneySum;
  tryingId: string;
  itemOf?: (id: string) => Item | undefined;
  /** A part's item changed (or removed, with null). */
  onMoney?: (next: Item | null, was: Item) => void;
}) {
  const [open, setOpen] = useState<string | null>(null);
  const m = sum.money;
  const usualItem = (): Item | undefined => itemOf?.("usual") ?? undefined;
  const total =
    m.kind === "short"
      ? { words: `Short by ${short(lowest(sum))}`, figure: cash(-sum.figure) }
      : m.kind === "no-usual"
        ? { words: `Left in ${m.month}`, figure: cash(sum.figure) }
        : {
            words: `Left until ${short("until" in m && m.until ? m.until : (sum.parts.at(-1)?.day ?? ""))}`,
            figure: cash(sum.figure),
          };
  const after = afterSum(m);
  return (
    <div className="sum">
      <ul className="sum-parts">
        {sum.parts.map((part, i) => {
          const key = `${part.id}@${part.day}@${i}`;
          const item = part.kind === "usual" ? usualItem() : itemOf?.(part.id);
          const editable = Boolean(item && onMoney);
          const expanded = open === key;
          return (
            <li key={key}>
              <button
                type="button"
                className="sum-part"
                aria-expanded={editable ? expanded : undefined}
                disabled={!editable}
                onClick={() => setOpen(expanded ? null : key)}
              >
                <b className="sum-title">{part.title}</b>
                <span className="sum-effect">{part.kind === "balance" ? cash(part.effect) : signed(part.effect)}</span>
                <small>{partFrom(part, item, tryingId)}</small>
              </button>
              {expanded && item && onMoney && (
                <MoneyEdit
                  item={item}
                  removable={part.kind !== "try" && part.id !== tryingId}
                  onChange={(next) => onMoney(next, item)}
                  onDone={() => setOpen(null)}
                />
              )}
            </li>
          );
        })}
      </ul>
      <p className="sum-total">
        <span>{total.words}</span>
        <b className="sum-figure">{total.figure}</b>
      </p>
      {after && <p className="try-quiet">{after}</p>}
      {onMoney && <p className="try-quiet">Tap a line to change it.</p>}
    </div>
  );
}

/** Change one amount, or take the thing out. A usual week is a range. */
function MoneyEdit({
  item,
  removable,
  onChange,
  onDone,
}: {
  item: Item;
  removable: boolean;
  onChange: (next: Item | null) => void;
  onDone: () => void;
}) {
  const a = item.amount;
  const [text, setText] = useState(
    Array.isArray(a) ? `${a[0]} to ${a[1]}` : typeof a === "number" ? String(Math.abs(a)) : "",
  );
  const [wrong, setWrong] = useState(false);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const read = readAmount(text);
    if (!read) return setWrong(true);
    if (Array.isArray(a)) {
      const [lo, hi] = Array.isArray(read.value) ? read.value : [read.value, read.value];
      onChange({ ...item, amount: [lo, hi] });
    } else {
      if (Array.isArray(read.value)) return setWrong(true);
      const sign = typeof a === "number" && a < 0 ? -1 : 1;
      onChange({ ...item, amount: sign * Math.abs(read.value) });
    }
    onDone();
  };
  return (
    <form className="sum-edit" onSubmit={submit}>
      <Field
        label={Array.isArray(a) ? "A usual week" : "Amount"}
        inputMode="decimal"
        autoComplete="off"
        value={text}
        hint={wrong ? "I couldn’t read that amount." : undefined}
        onChange={(e) => {
          setText(e.currentTarget.value);
          setWrong(false);
        }}
      />
      <div className="j-row">
        <Button type="submit" look="solid">
          Use it
        </Button>
        {removable && (
          <Button look="quiet" onClick={() => onChange(null)}>
            Remove {midSentence(item.title)}
          </Button>
        )}
      </div>
    </form>
  );
}
