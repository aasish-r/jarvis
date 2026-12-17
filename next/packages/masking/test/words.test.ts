// Amounts in words and small figures beside money words must never leave readable; dates, times and counts must,
// or Claude can't place anything. Each sentence is invented. Both halves run the device's masker and the server's
// refusal (`leaks`), since the two must agree.
import { describe, expect, it } from "vitest";
import { leaks, masker } from "../src/index.ts";

/** A sentence and the words in it that must not leave. */
const HIDE: [string, string[]][] = [
  ["Pay Ravi two lakh rupees before friday", ["two lakh", "rupees"]],
  ["pay meera two lakh rupees", ["two lakh"]],
  ["rent is twenty two k", ["twenty two"]],
  ["send 45 hundred to meera", ["45"]],
  ["45$ for the book", ["45"]],
  ["$45 for the book", ["45"]],
  ["spent 99 on lunch", ["99"]],
  ["spent 45 at the cafe yesterday", ["45"]],
  ["pay ravi 50 for the cab", ["50"]],
  ["i owe meera 20", ["20"]],
  ["lend him two lakh rupees and meera five thousand for the dress", ["two lakh", "five thousand"]],
  ["dhai hazaar for the gift", ["dhai hazaar"]],
  ["sangeet costs dedh lakh", ["dedh lakh"]],
  ["need sawa lakh by march", ["sawa lakh"]],
  ["saade teen hazaar for the tickets", ["saade teen hazaar"]],
  ["do lakh for the wedding", ["do lakh"]],
  ["paanch hazaar to mum", ["paanch hazaar"]],
  ["forty five thousand for the laptop", ["forty five thousand"]],
  ["one and a half lakh for the bike", ["one and a half lakh"]],
  ["half a lakh for the trip", ["half a lakh"]],
  ["a lakh for goa", ["a lakh"]],
  ["saving for a scooter 95 thousand", ["95"]],
  ["scooter 95k", ["95"]],
  ["new laptop 90k", ["90"]],
  ["fees 12 thousand on 5 jan", ["12 thousand"]],
  ["two lakh fifty thousand for the car", ["two lakh", "fifty thousand"]],
  ["fifty rupees for parking", ["fifty"]],
  ["rs fifty for chai", ["fifty"]],
  ["it cost 80 bucks", ["80"]],
  ["budget 30 for the gift", ["30"]],
  ["tip 15 to the driver", ["15"]],
  ["borrowed 40 from sam", ["40"]],
  ["salary twenty five k on the 1st", ["twenty five"]],
  ["call meera on nine eight four five zero one two three four five", ["nine eight four five"]],
  ["my number is double nine eight four five six seven three two one", ["double nine", "eight four five"]],
  ["ring ravi at nine one two three four five six seven", ["nine one two three"]],
  ["transfer 50 to ravi tonight", ["50"]],
];

/** A sentence with no money in it: every count, date and time must reach Claude as written. */
const KEEP: string[] = [
  "gym 3x a week",
  "gym 3x/week",
  "yoga twice a week",
  "run 4 times a week",
  "spent 5 hours on the pottery wheel",
  "long run of 2 hours on sunday",
  "dentist on 21 feb at 4pm",
  "goa 15-17 jan",
  "flight at 6:30 am on 3 jan",
  "party 5-6pm on saturday",
  "spent 2 weekends painting the room",
  "pay rent on 5 jan",
  "pay the fees by the 5th",
  "save the date 21 feb",
  "spent two hours at the market",
  "spent one day at the beach",
  "class for 6 weeks from 16 jan",
  "trip for 4 nights in march",
  "dinner for 6 people on friday",
  "half marathon on 3 jan",
  "do it on 21 feb",
  "teen cousins visiting on 2 jan",
  "two days in coorg",
  "three weekends of shifts",
  "zumba tues and thurs evenings",
  "meet in 2027 for the reunion",
  "exam on 12/01",
  "read for 30 mins daily",
  "spent 3 days in ooty",
  "walk 5 km every morning",
  "send 2 invites by friday",
  "an hour of practice every day",
];

/** Lower-case names next to a title or a hidden name. The device hides them; the person can show them. */
const NAMES: [string, string[]][] = [
  ["checkup with dr sharma on 12 jan", ["sharma"]],
  ["dinner at uncle ravi's on friday", ["ravi"]],
  ["lunch with priya iyer on sunday", ["priya", "iyer"]],
  ["visit aunty meera on 2 jan", ["meera"]],
  ["call mrs iyer about the fees", ["iyer"]],
  ["meet ravi kumar at 5pm", ["ravi", "kumar"]],
];

const words = (s: string) =>
  s
    .toLowerCase()
    .split(/[^a-z0-9]+/)
    .filter(Boolean);

describe("money in words never leaves readable", () => {
  it.each(HIDE)("%s", (text, secret) => {
    const out = masker().mask(text).text;
    // The server refuses the raw sentence, and the device's copy has nothing left for it to refuse.
    expect(leaks(text).length).toBeGreaterThan(0);
    expect(leaks(out)).toEqual([]);
    const left = words(out);
    for (const s of secret) for (const w of words(s)) expect(left).not.toContain(w);
  });
});

describe("dates, times and counts go through as written", () => {
  it.each(KEEP)("%s", (text) => {
    expect(leaks(text)).toEqual([]);
    const out = masker().mask(text).text;
    for (const w of words(text).filter((x) => /\d|^(two|three|one|twice|teen|half|an)$/.test(x)))
      expect(words(out)).toContain(w);
  });
});

describe("names after a title or another name", () => {
  it.each(NAMES)("%s", (text, names) => {
    const m = masker();
    const out = m.mask(text).text;
    for (const n of names) expect(words(out)).not.toContain(n);
    // Shown when the person taps them.
    expect(masker({ shown: names }).mask(text).text).toContain(names[0] as string);
  });
});

it("has at least 60 sentences in both directions", () => {
  expect(HIDE.length + KEEP.length).toBeGreaterThanOrEqual(60);
});
