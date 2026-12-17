// Asked only when a yes with a price is being tried and one figure is missing: just that one, right there.
import { type Day, type Item, num } from "days";
import { type FormEvent, useId, useState } from "react";
import { Button } from "../ui/Button.tsx";
import { Field } from "../ui/Field.tsx";
import { readAmount } from "./money.ts";

export type Figure = "bank" | "pay" | "usual";

const ASK: Record<Figure, { title: string; label: string; hint: string }> = {
  bank: { title: "What’s in the bank today?", label: "Today, roughly", hint: "Like 52k, or 52,000" },
  pay: { title: "When are you next paid, and how much?", label: "How much", hint: "Like 90k" },
  usual: {
    title: "What does a usual week cost you?",
    label: "Food, travel, small things",
    hint: "A range is fine: 3k to 5k",
  },
};

const said = (today: Day) => ({ kind: "said" as const, note: "your answer", on: today });

export function MoneyAsk({
  figure,
  today,
  kept,
  onFigure,
  onSkip,
}: {
  figure: Figure;
  today: Day;
  /** The weeks are kept: the figure goes into the keep, locked, so "stays on this device" would be untrue. */
  kept?: boolean;
  /** The new item, and a currency if the person wrote one. */
  onFigure: (item: Item, currency?: string) => void;
  onSkip: () => void;
}) {
  const id = useId();
  const [amount, setAmount] = useState("");
  const [day, setDay] = useState("");
  const [wrong, setWrong] = useState<string | null>(null);
  const ask = ASK[figure];

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const a = readAmount(amount);
    if (!a) return setWrong("I couldn’t read that amount.");
    const make = (rest: Omit<Item, "id" | "of" | "yes" | "basis">): Item => ({
      id: `said-${figure}-${crypto.randomUUID().slice(0, 8)}`,
      of: null,
      yes: true,
      basis: said(today),
      ...rest,
    });
    if (figure === "usual") {
      const [lo, hi] = Array.isArray(a.value) ? a.value : [a.value, a.value];
      return onFigure(make({ title: "Usual week", when: null, hours: 0, amount: [lo, hi] }), a.currency);
    }
    if (Array.isArray(a.value)) return setWrong("One amount, please.");
    if (figure === "bank")
      return onFigure(
        make({ title: "In the bank", when: { from: today }, hours: 0, have: true, amount: a.value }),
        a.currency,
      );
    if (!/^\d{4}-\d{2}-\d{2}$/.test(day) || num(day) <= num(today)) return setWrong("Pick the next pay day.");
    const at = Number(day.slice(8));
    return onFigure(
      make({ title: "Pay", when: { rule: { at: at >= 29 ? 31 : at, from: day } }, hours: 0, amount: a.value }),
      a.currency,
    );
  };

  return (
    <form className="money-ask" onSubmit={submit} aria-labelledby={id}>
      <h3 id={id}>{ask.title}</h3>
      {figure === "pay" && (
        <Field
          label="Next pay day"
          type="date"
          min={today}
          value={day}
          onChange={(e) => setDay(e.currentTarget.value)}
        />
      )}
      <Field
        label={ask.label}
        hint={ask.hint}
        inputMode="decimal"
        autoComplete="off"
        value={amount}
        onChange={(e) => {
          setAmount(e.currentTarget.value);
          setWrong(null);
        }}
      />
      {wrong && (
        <p className="say-error" role="alert">
          {wrong}
        </p>
      )}
      <p className="try-quiet">
        {kept ? "It’s kept with your weeks, locked before it leaves." : "It stays on this device."}
      </p>
      <div className="j-row">
        <Button type="submit">Use it</Button>
        <Button look="quiet" onClick={onSkip}>
          Not now
        </Button>
      </div>
    </form>
  );
}
