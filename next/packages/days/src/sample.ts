// Meera is invented. Her weeks are what a visitor sees before typing anything. Dates follow the visitor's
// own today, so the sample never goes stale.
import { iso, monday, num } from "./dates.ts";
import type { Day, Item } from "./types.ts";

export interface Sample {
  who: string;
  items: Item[];
  /** The yes the visitor is invited to try. It has no day until they put it on a weekend. */
  yes: Item;
  /** Saturday of the weekend where the cost is plainest. */
  bestSaturday: Day;
}

export function sample(today: Day): Sample {
  const m = monday(num(today));
  /** Day `d` (0 = Monday) of the week `w` weeks from now. */
  const at = (w: number, d: number): Day => iso(m + w * 7 + d);
  const items: Item[] = [
    { id: "race", of: null, title: "Half marathon", hue: "coral", when: { from: at(9, 6) }, yes: true },
    {
      id: "run",
      of: "race",
      title: "Run",
      hours: 1,
      flex: true,
      yes: true,
      when: { rule: { days: "-T-T---", from: at(1, 0) } },
    },
    {
      id: "long",
      of: "race",
      title: "Long run",
      hours: 2.5,
      flex: true,
      yes: true,
      when: { rule: { days: "-----S-", from: at(2, 0), until: at(8, 6) } },
    },
    { id: "shop", of: null, title: "Shop opens", hue: "amber", when: { from: at(10, 6) }, yes: true },
    { id: "kiln", of: "shop", title: "Kiln install", when: { from: at(3, 5), to: at(3, 6) }, yes: true },
    { id: "fair", of: "shop", title: "Pottery fair", when: { from: at(7, 5), to: at(7, 6) }, yes: true },
    { id: "hours", of: "shop", title: "Shop hours", hours: 5, flex: false, yes: true, when: { from: at(4, 5) } },
    { id: "hours2", of: "shop", title: "Shop hours", hours: 5, flex: false, yes: true, when: { from: at(8, 5) } },
    { id: "dad", of: null, title: "Dad’s 60th", hue: "violet", when: { from: at(1, 5), to: at(1, 6) }, yes: true },
    { id: "wedding", of: "dad", title: "Wedding", when: { from: at(5, 5), to: at(5, 6) }, yes: true },
  ];
  return {
    who: "Meera",
    items,
    yes: { id: "goa", of: null, title: "Goa", hue: "teal", when: null, yes: false },
    bestSaturday: at(4, 5),
  };
}
