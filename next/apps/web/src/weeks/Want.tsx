// One want on its own: everything else fades, and its pieces are listed with what each rests on.
// Change a day, rename or remove, right here; the weeks move as you do it, and undo is one tap away.
import { type Day, type Hue, type Item, num, plus, ruleOf, spanOf } from "days";
import { type ReactNode, useState } from "react";
import { Button } from "../ui/Button.tsx";
import { Chip } from "../ui/Chip.tsx";
import { Field } from "../ui/Field.tsx";
import { hueClass } from "../ui/hue.ts";
import { Sheet } from "../ui/Sheet.tsx";
import { readAmount } from "./amount.ts";
import { edited, isPurchase } from "./cost.ts";
import { basisWords, cash, midSentence, WEEKDAYS, whenWords } from "./words.ts";

/** "₹61,000", "₹3,000 to ₹5,000 a week": an amount as it reads beside a name. */
const amountWords = (a: Item["amount"]): string =>
  Array.isArray(a) ? `${cash(a[0])} to ${cash(a[1])} a week` : typeof a === "number" ? cash(Math.abs(a)) : "";

export interface WantProps {
  items: Item[];
  /** The block that was tapped: a want, or one of its pieces. */
  id: string;
  hue: (want: string) => Hue;
  /** A change, with the few words that say what changed (for the undo line). */
  onItems: (next: Item[], said: string) => void;
  onClose: () => void;
  /** More about one item, under what it rests on: what left this device for it. */
  extra?: (item: Item) => ReactNode;
}

export function Want({ items, id, hue, onItems, onClose, extra }: WantProps) {
  const tapped = items.find((i) => i.id === id);
  const want = tapped?.of ? items.find((i) => i.id === tapped.of) : tapped;
  const pieces = want ? items.filter((i) => i.of === want.id) : [];
  // A want with no day and nothing under it is still listed, so its day can be set right here.
  const list = want ? [...(want.when || pieces.length === 0 ? [want] : []), ...pieces] : [];
  // What was tapped opens ready to change or remove: that is why it was tapped.
  const [open, setOpen] = useState<string | null>(() => (list.some((i) => i.id === id) ? id : null));
  if (!want) return null;
  const color = hueClass(hue(want.id));

  // A change by hand makes the item the person's own, so reading the same mail again never undoes it.
  const change = (next: Item, said: string) =>
    onItems(
      items.map((i) => (i.id === next.id ? edited(next) : i)),
      said,
    );
  const remove = (item: Item) => {
    const gone = new Set([item.id, ...(item.id === want.id ? pieces.map((p) => p.id) : [])]);
    onItems(
      items.filter((i) => !gone.has(i.id)),
      `Removed ${midSentence(item.title)}.`,
    );
    if (item.id === want.id) onClose();
  };

  return (
    <Sheet
      title={
        <span className={`want-head ${color}`}>
          <span className="want-dot" aria-hidden="true" />
          {want.title}
        </span>
      }
      actions={
        <Button look="solid" wide onClick={onClose}>
          Done
        </Button>
      }
    >
      <p className="want-basis">{basisWords(want.basis)}</p>
      {extra?.(want)}
      {!want.when && pieces.length === 0 && !isPurchase(want) && (
        <p className="try-quiet">No day yet, so I can’t show what it takes. Give it a day below.</p>
      )}
      <ul className="want-list">
        {list.map((item) => (
          <li key={item.id}>
            <button
              type="button"
              className={`want-piece ${color}`}
              aria-expanded={open === item.id}
              aria-current={item.id === id || undefined}
              onClick={() => setOpen(open === item.id ? null : item.id)}
            >
              <i aria-hidden="true" />
              <b>{item.title}</b>
              <span className="want-when">
                {isPurchase(item)
                  ? amountWords(item.amount)
                  : [item.amount != null ? amountWords(item.amount) : "", item.when ? whenWords(item) : ""]
                      .filter(Boolean)
                      .join(", ") || whenWords(item)}
              </span>
              {item.basis && item.id !== want.id && <small>{basisWords(item.basis)}</small>}
            </button>
            {open === item.id && (
              <>
                {item.id !== want.id && extra?.(item)}
                <Edit item={item} onChange={change} onRemove={() => remove(item)} />
              </>
            )}
          </li>
        ))}
      </ul>
      {!list.some((i) => i.id === want.id) && (
        <Button look="quiet" onClick={() => remove(want)}>
          Remove {midSentence(want.title)}
        </Button>
      )}
    </Sheet>
  );
}

/** The amount, changed by hand. Money out stays out and money in stays in; a usual week is a range. */
function AmountField({ item, onChange }: { item: Item; onChange: (next: Item, said: string) => void }) {
  const a = item.amount;
  const [wrong, setWrong] = useState(false);
  const shown = Array.isArray(a) ? `${a[0]} to ${a[1]}` : typeof a === "number" ? String(Math.abs(a)) : "";
  const set = (text: string) => {
    if (text.trim() === shown) return;
    const read = readAmount(text);
    if (!read) return setWrong(true);
    setWrong(false);
    if (Array.isArray(a)) {
      const [lo, hi] = Array.isArray(read.value) ? read.value : [read.value, read.value];
      return onChange({ ...item, amount: [lo, hi] }, `Changed ${midSentence(item.title)}.`);
    }
    if (Array.isArray(read.value)) return setWrong(true);
    const sign = typeof a === "number" && a < 0 ? -1 : 1;
    onChange({ ...item, amount: sign * Math.abs(read.value) }, `Changed ${midSentence(item.title)}.`);
  };
  return (
    <Field
      label={Array.isArray(a) ? "A usual week" : item.have ? "What was in it" : "Amount"}
      inputMode="decimal"
      autoComplete="off"
      defaultValue={shown}
      hint={wrong ? "I couldn’t read that amount." : undefined}
      onBlur={(e) => set(e.currentTarget.value)}
      onKeyDown={(e) => e.key === "Enter" && set(e.currentTarget.value)}
    />
  );
}

function Edit({
  item,
  onChange,
  onRemove,
}: {
  item: Item;
  onChange: (next: Item, said: string) => void;
  onRemove: () => void;
}) {
  const span = spanOf(item);
  const rule = ruleOf(item);
  const rename = (title: string) => {
    const t = title.trim();
    if (t && t !== item.title) onChange({ ...item, title: t }, `Renamed to ${t}.`);
  };
  /** Moving a dated thing keeps its length: a weekend stays a weekend. */
  const move = (from: Day) => {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(from)) return;
    const length = span ? num(span.to ?? span.from) - num(span.from) : 0;
    const to = length ? plus(from, length) : undefined;
    onChange({ ...item, when: to ? { from, to } : { from } }, `Moved ${midSentence(item.title)}.`);
  };
  const toggle = (d: number) => {
    if (!rule?.days) return;
    const days = [...rule.days].map((c, i) => (i === d ? (c === "-" ? (WEEKDAYS[i]?.[0] ?? "x") : "-") : c)).join("");
    onChange({ ...item, when: { rule: { ...rule, days } } }, `Changed ${midSentence(item.title)}.`);
  };

  return (
    <div className="want-edit">
      <Field
        label="Name"
        defaultValue={item.title}
        onBlur={(e) => rename(e.currentTarget.value)}
        onKeyDown={(e) => e.key === "Enter" && rename(e.currentTarget.value)}
      />
      {item.amount != null && <AmountField item={item} onChange={onChange} />}
      {(span || (!rule && item.hours !== 0)) && (
        <Field
          label={span?.to && span.to !== span.from ? "Starts" : "Day"}
          type="date"
          defaultValue={span?.from ?? ""}
          onChange={(e) => move(e.currentTarget.value)}
        />
      )}
      {rule?.days && (
        <fieldset className="j-field">
          <legend className="j-field__label">Days</legend>
          <div className="want-days">
            {WEEKDAYS.map((name, i) => (
              <Chip
                key={name}
                mono
                pressed={(rule.days?.[i] ?? "-") !== "-"}
                aria-label={name}
                onClick={() => toggle(i)}
              >
                {name[0]}
              </Chip>
            ))}
          </div>
        </fieldset>
      )}
      <div>
        <Button onClick={onRemove}>Remove {midSentence(item.title)}</Button>
      </div>
    </div>
  );
}
