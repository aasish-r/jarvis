// Meera's weeks with money, for the sample page. Everything here is invented: the person, the amounts, the
// bookings. Dates follow the visitor's own today, so the sample never goes stale.
import { type Day, type Item, plus, sample } from "days";

export function meera(today: Day): Item[] {
  const s = sample(today);
  const fri = plus(s.bestSaturday, -1);
  const basis: Record<string, Item["basis"]> = {
    race: { kind: "mail", note: "race entry", on: plus(today, -40) },
    kiln: { kind: "mail", note: "Kilnworks booking", on: plus(today, -9) },
    dad: { kind: "calendar", note: "family calendar", on: plus(today, -21) },
    wedding: { kind: "mail", note: "wedding invite", on: plus(today, -14) },
  };
  // The cousin's wedding is its own want, not a piece of Dad's 60th: tapping it should say so.
  const items = s.items.map((i) => {
    const own = i.id === "wedding" ? { ...i, of: null, title: "Cousin’s wedding", hue: "pink" as const } : i;
    return basis[i.id] ? { ...own, basis: basis[i.id] } : own;
  });
  const goa: Item = {
    ...s.yes,
    when: { from: fri, to: plus(fri, 2) },
    amount: -28000,
    basis: { kind: "said", note: "message from Ravi", on: today },
  };
  // Money: what she has today, what is already promised, and what a week usually costs her.
  const money: Item[] = [
    {
      id: "have",
      of: null,
      title: "Bank",
      when: { from: today },
      yes: true,
      have: true,
      amount: 52000,
      hours: 0,
      basis: { kind: "said", note: "Meera’s answer", on: today },
    },
    {
      id: "pay",
      of: null,
      title: "Pay",
      when: { rule: { at: 31, from: today } },
      yes: true,
      amount: 92000,
      hours: 0,
      basis: { kind: "said", note: "Meera’s answer", on: today },
    },
    {
      id: "rent",
      of: null,
      title: "Rent",
      when: { rule: { at: 1, from: today } },
      yes: true,
      amount: -22000,
      hours: 0,
      basis: { kind: "said", note: "Meera’s answer", on: today },
    },
    {
      id: "card",
      of: null,
      title: "Card bill",
      when: { from: plus(today, 11) },
      yes: true,
      amount: -18400,
      hours: 0,
      basis: { kind: "mail", note: "Card statement", on: plus(today, -3) },
    },
    {
      id: "everyday",
      of: null,
      title: "Everyday spending",
      when: null,
      yes: true,
      amount: [2100, 6800],
      basis: { kind: "said", note: "Meera’s answer", on: today },
    },
  ];
  return [...items, ...money, goa];
}
