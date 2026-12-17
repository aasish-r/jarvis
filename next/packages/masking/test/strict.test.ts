// The second round of sentences, all invented (Meera, Ravi, Kavya are made up). The first half are ways of writing
// money, codes and names that used to leave readable; the second half are dates, times, counts and lengths that
// must still reach Claude; the last list is what the strict number rule and the opening-word rule cover that they
// needn't, kept here so the README's account of over-covering stays true.
import { describe, expect, it } from "vitest";
import { leaks, masker } from "../src/index.ts";

/** A sentence and the words in it that must not leave. */
const HIDE: [string, string[]][] = [
  // Scale words and signs.
  ["trip will be five grand", ["five", "grand"]],
  ["goa trip 5 grand", ["5", "grand"]],
  ["goa trip 2.5 L all in", ["2", "5", "l"]],
  ["budget for goa 2.5 L", ["2", "5", "l"]],
  ["dinner was 30€", ["30"]],
  ["book 45₹", ["45"]],
  ["lunch 45£", ["45"]],
  ["rent is 22 thou", ["22", "thou"]],
  ["rent is twenty two thou", ["twenty", "two", "thou"]],
  ["I make 18 LPA", ["18", "lpa"]],
  ["ctc 24 lpa from april", ["24", "lpa"]],
  ["a grand for the trip", ["grand"]],
  ["sixty k for the course", ["sixty"]],
  ["lend him 30 quid", ["30"]],
  // Money with no figure.
  ["hundred bucks for the cab", ["hundred"]],
  ["thousand rupees for the gift", ["thousand"]],
  ["lakh rupees for kavya's fees", ["lakh"]],
  ["couple of lakhs for the wedding", ["couple", "lakhs"]],
  ["few lakhs for the car", ["few", "lakhs"]],
  ["a couple of grand for the sofa", ["couple", "grand"]],
  ["few thousand rupees for the repair", ["few", "thousand"]],
  ["hundreds of dollars on the course", ["hundreds", "dollars"]],
  ["need to sort ravi's loan, owe him a couple of lakhs, before diwali", ["couple", "lakhs"]],
  // Hindi numbers, 11 to 99 and hundreds.
  ["tees hazaar for the phone", ["tees", "hazaar"]],
  ["chalis hazaar for the course", ["chalis"]],
  ["pandrah hazaar for the bike", ["pandrah"]],
  ["assi hazaar for the scooter", ["assi"]],
  ["ikkis hazaar for the fridge", ["ikkis"]],
  ["nabbe hazaar on the bike", ["nabbe"]],
  ["pachas hazaar advance to the landlord", ["pachas"]],
  ["do sau for the auto", ["sau"]],
  ["paanch sau rupaye for flowers", ["paanch", "sau"]],
  ["dedh sau for parking", ["dedh", "sau"]],
  ["aath sau ka bill", ["aath", "sau"]],
  ["kavya's school trip after the exams, maybe tees hazaar", ["tees"]],
  // Figures said as two numbers, and decimals.
  ["twelve fifty for the cab", ["twelve", "fifty"]],
  ["cab was twelve fifty", ["twelve", "fifty"]],
  ["fifteen fifty for the shoes", ["fifteen", "fifty"]],
  ["ninety nine for the app", ["ninety", "nine"]],
  ["transfer two point five lakh to ravi", ["two", "point", "five", "lakh"]],
  ["spend 1/2 lakh on goa", ["1", "2", "lakh"]],
  ["the stay is 3.5 for two nights", ["3", "5"]],
  // Bare figures beside "for" when buying, or "each": prices.
  ["got a dress for 90", ["90"]],
  ["bought the pot for 18", ["18"]],
  ["movie tickets 60 each", ["60"]],
  ["tickets 75 a head", ["75"]],
  ["dinner came to 85 per person", ["85"]],
  ["chai for the team, around 15 each", ["15"]],
  // Caught only by the strict rule: a number that is no date, time, count or length.
  ["coffee 60 with ravi", ["60"]],
  ["she quoted 40 for the haircut", ["40"]],
  ["the cab was 35", ["35"]],
  ["cab was 12.50", ["12", "50"]],
  ["mom gave me 50 for diwali", ["50"]],
  ["gift for kavya about seventy five", ["seventy", "five"]],
  // Phones and codes read out.
  ["call meera on nine eight four five, oh one, twenty three, forty five", ["nine", "twenty", "forty"]],
  ["call meera on ninety eight forty five zero one twenty three forty five", ["ninety", "forty", "twenty"]],
  ["meera's number is nau aath chaar paanch shunya ek do teen chaar paanch", ["nau", "aath", "shunya"]],
  ["call ravi on nine eight double four five one two three four", ["nine", "double"]],
  ["my pin is four four one two", ["four"]],
  ["the code is four four one two seven seven", ["four", "seven"]],
  ["the code for kavya's locker is four four one two seven seven, after pongal", ["four", "seven"]],
  ["pin is one one nine nine", ["nine"]],
  ["the otp is nine one two three four five", ["nine", "five"]],
  // Emails read out.
  ["meera dot iyer at gmail dot com", ["meera", "iyer", "gmail"]],
  ["ravi dot kumar at example dot in", ["ravi", "kumar", "example"]],
];

/** Names in shapes the first round missed. Hidden on the device; `leaks` can't see names, so only the masker. */
const NAMES: [string, string[]][] = [
  ["lunch w ravi on sat", ["ravi"]],
  ["drinks w/ ravi sat", ["ravi"]],
  ["ravi bday sat", ["ravi"]],
  ["kavya birthday party sat", ["kavya"]],
  ["appt with dr. kestrel on 12 jan", ["kestrel"]],
  ["dr.kestrel appt 12 jan", ["kestrel"]],
  ["Dinner is booked. meera is coming too", ["meera"]],
];

/** Dates, times, counts and lengths: every figure and number word reaches Claude as typed. */
const KEEP: string[] = [
  "meet at 10 on saturday",
  "class at 11 on mon",
  "from 10 to 12 on sunday",
  "goa 21-23 feb",
  "party on the 21st",
  "dentist on 21 at 4pm",
  "15 people for dinner",
  "3 cousins arriving on 2 jan",
  "12 invites to send",
  "run 21 km on sunday",
  "read 20 pages a day",
  "twenty minutes of yoga",
  "fifteen people at the party",
  "eleven days in kerala",
  "exam on 12/01",
  "trip from 4 jan for 7 weeks",
  "jan 15 to jan 17 in ooty",
  "back by 18 feb",
  "40 mins on the bike",
  "1st and 15th of every month",
  "the 5th of jan",
  "until 11 tonight",
  "between 10 and 12 on sat",
  "45 minute call with the team",
  "10 more days of training",
  "12 long runs before the race",
  "sat 23 jan",
  "wed 14 for the dentist",
  "gym 4x a week",
  "90 mins of practice",
  "11:30 at the station",
  "back on the 28th",
  "18 holes of golf",
  "5-6pm on friday",
  "10am standup",
  "2 hrs on sunday",
  "twelve weeks of physio",
  "the 3rd week of march",
  "dinner at 7:45 with the team",
  "dinner at 7.30 on friday",
  "retreat 14-16 march",
  "dinner for 6 on friday",
  "teen cousins visiting on 2 jan",
];

/** Covered though harmless. Each costs Claude some meaning, never privacy; the person can't show a number. */
const OVER: [string, string][] = [
  ["flat 12 near the park", "12"],
  ["dinner for 12 on friday", "12"],
  ["chapter 12 by friday", "12"],
  ["ravi turning 40 on sat", "40"],
  ["team of 11 for the match", "11"],
  ["bus 21 to the office", "21"],
  ["kiln install on sat", "kiln"],
  ["zumba tues and thurs evenings", "zumba"],
];

const words = (s: string) =>
  s
    .toLowerCase()
    .split(/[^\p{L}0-9]+/u)
    .filter(Boolean);

describe("money, codes and contacts in the shapes the first round missed", () => {
  it.each(HIDE)("%s", (text, secret) => {
    const out = masker().mask(text).text;
    expect(leaks(text).length, "the server refuses the raw sentence").toBeGreaterThan(0);
    expect(leaks(out), out).toEqual([]);
    const left = words(out);
    for (const s of secret) expect(left, out).not.toContain(s);
  });
});

describe("names after w/, a dotted title, or opening a sentence", () => {
  it.each(NAMES)("%s", (text, names) => {
    const out = masker().mask(text).text;
    for (const n of names) expect(words(out), out).not.toContain(n);
  });
});

describe("dates, times, counts and lengths still go through", () => {
  it.each(KEEP)("%s", (text) => {
    expect(leaks(text)).toEqual([]);
    const out = masker().mask(text).text;
    const numberish = /\d|^(one|two|three|eleven|twelve|fifteen|twenty|teen)$/;
    for (const w of words(text).filter((x) => numberish.test(x))) expect(words(out), out).toContain(w);
  });
});

describe("what the strict rule over-covers, as the README says", () => {
  it.each(OVER)("%s", (text, covered) => {
    expect(words(masker().mask(text).text)).not.toContain(covered);
  });
});

it("adds at least 80 sentences in both directions", () => {
  expect(HIDE.length + NAMES.length + KEEP.length).toBeGreaterThanOrEqual(80);
});
