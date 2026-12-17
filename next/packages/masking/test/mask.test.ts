import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import { detect, findAmounts, leaks, masker, unmask } from "../src/index.ts";

// Every value here is invented. The card number is the standard test number; the rest are made up.
const PLANTED = {
  card: "4111 1111 1111 1111",
  account: "a/c 50100123456789",
  phoneUk: "+44 7700 900123",
  phoneUs: "(415) 555-0123",
  phoneIn: "98765 43210",
  email: "ravi.k@example.com",
  otp: "The OTP for your Fooapp login is 552901",
  amount: "₹28,500",
};
const digitsOf = (s: string) => s.replace(/\D/g, "");

describe("masking a sentence", () => {
  it("never lets a planted value out, in any form", () => {
    const text = `Goa with Ravi Kumar 15-17 Jan, ${PLANTED.amount}. Card ${PLANTED.card}, ${PLANTED.account}, call ${PLANTED.phoneUk} or ${PLANTED.phoneUs} or ${PLANTED.phoneIn}, mail ${PLANTED.email}. ${PLANTED.otp}`;
    const out = masker().mask(text).text;
    for (const v of ["Ravi", "Kumar", "28,500", "ravi.k", "example.com", "552901", "Fooapp"])
      expect(out).not.toContain(v);
    const d = digitsOf(out);
    for (const v of Object.values(PLANTED)) {
      const digits = digitsOf(v);
      if (digits.length >= 3) expect(d).not.toContain(digits);
    }
    expect(leaks(out)).toEqual([]);
    // Dates stay readable: Claude needs them.
    expect(out).toContain("15-17 Jan");
  });

  it("gives the same value the same placeholder, and puts values back on the device", () => {
    const m = masker();
    const a = m.mask("Dinner with Ravi on friday, 3k");
    const b = m.mask("Ravi’s birthday");
    expect(a.text).toBe("Dinner with [[NAME1]] on friday, [[AMT1]]");
    expect(b.text).toBe("[[NAME1]]’s birthday");
    expect(unmask(a.text, m.values)).toBe("Dinner with Ravi on friday, 3k");
    expect(m.values.get("[[AMT1]]")?.amount).toBe(3000);
    expect(unmask("[[NAME7]] party", m.values)).toBeNull();
  });

  it("hides names after with/to/in even in lower case, and says so in the segments", () => {
    const { text, segments } = masker().mask("goa with ravi and sam, then a trip to coorg");
    // "goa" opens the sentence, so it is covered as a name too.
    expect(text).toBe("[[NAME1]] with [[NAME2]] and [[NAME3]], then a trip to [[PLACE1]]");
    expect(segments.filter((s) => s.hidden).map((s) => [s.real, s.why])).toEqual([
      ["goa", "name"],
      ["ravi", "name"],
      ["sam", "name"],
      ["coorg", "place"],
    ]);
  });

  it("lets a lower-case name with no clue around it through, as the README admits", () => {
    // The opening word is covered; "ravi" in the middle, with no clue around it, is not.
    expect(masker().mask("goa trip, ravi is coming").text).toBe("[[NAME1]] trip, ravi is coming");
  });

  it("hides what the person taps, and shows a name or place they tap, but never a figure", () => {
    const m = masker({ hidden: ["new laptop"], shown: ["Goa", "28k"] });
    expect(m.mask("Goa trip, maybe a new laptop, 28k").text).toBe("Goa trip, maybe a [[HIDDEN1]], [[AMT1]]");
  });

  it("treats a typed [[ as text, not a placeholder", () => {
    const out = masker().mask("note [[AMT1]] here").text;
    expect(out).not.toContain("[[AMT1]]");
    expect(leaks(out)).toEqual([]);
  });

  it("finds nothing left to leak in its own output, for any mix of risky pieces", () => {
    const pieces = [
      "Ravi",
      "goa",
      "with",
      "and",
      "the",
      "28k",
      "₹1,20,000",
      "1.5 lakh",
      "$2,000",
      "64,200",
      "100",
      "12",
      "2027",
      "15-17 jan",
      "2027-01-15",
      "12/01",
      "4:30pm",
      "3x",
      PLANTED.card,
      PLANTED.phoneUk,
      PLANTED.phoneIn,
      PLANTED.account,
      PLANTED.email,
      "otp is 552901",
      "pin: 4821",
      "98 76 54 32 10",
      "[[AMT1]]",
      "[[",
      "]]",
      ",",
      ".",
    ];
    fc.assert(
      fc.property(fc.array(fc.constantFrom(...pieces), { maxLength: 12 }), (xs) => {
        const text = xs.join(" ");
        expect(leaks(masker().mask(text).text)).toEqual([]);
      }),
      { numRuns: 400 },
    );
  });

  it("restores exactly what it hid when the text has no brackets", () => {
    const pieces = ["Ravi", "goa", "with", "28k", "64,200", PLANTED.email, PLANTED.phoneUk, "on", "15 jan", "Meera’s"];
    fc.assert(
      fc.property(fc.array(fc.constantFrom(...pieces), { maxLength: 10 }), (xs) => {
        const text = xs.join(" ");
        const m = masker();
        expect(unmask(m.mask(text).text, m.values)).toBe(text);
      }),
      { numRuns: 200 },
    );
  });
});

describe("detectors", () => {
  it("catches the OTP phrasing the spike missed", () => {
    expect(detect("The OTP for your Fooapp login is 552901").map((d) => [d.type, d.value])).toEqual([
      ["otp", "552901"],
    ]);
  });

  it("catches phones outside India", () => {
    for (const p of [
      "+44 7700 900123",
      "+1 (415) 555-0123",
      "(415) 555-0123",
      "415-555-0123",
      "+971 50 123 4567",
      "020 7946 0958",
    ]) {
      expect(detect(`call ${p} today`).map((d) => d.type)).toEqual(["phone"]);
    }
  });

  it("does not take a date range or a time for a phone", () => {
    expect(detect("goa 15-17 jan at 4:30pm, back 2027-01-18")).toEqual([]);
  });
});

describe("amounts", () => {
  const values = (s: string) => findAmounts(s).map((a) => a.value);
  it("reads Indian and other ways of writing money", () => {
    expect(values("28k")).toEqual([28000]);
    expect(values("₹1,20,000")).toEqual([120000]);
    expect(values("1.5 lakh and 2L")).toEqual([150000, 200000]);
    expect(values("rs.500 and 500/-")).toEqual([500, 500]);
    expect(findAmounts("$2,000")[0]?.currency).toBe("USD");
    expect(values("3-5k a week")).toEqual([[3000, 5000]]);
    expect(values("rent 22000")).toEqual([22000]);
    // Half a lakh is half of one, not two; "grand", "thou" and a spaced "L" are scales; a sign may come after.
    expect(values("spend 1/2 lakh on goa")).toEqual([50000]);
    expect(values("five grand, 22 thou, 2.5 L all in")).toEqual([5000, 22000, 250000]);
    expect(values("dinner was 30€, book 45₹")).toEqual([30, 45]);
    expect(values("two point five lakh, tees hazaar, assi hazaar, do sau")).toEqual([250000, 30000, 80000, 200]);
    expect(values("hundred bucks, lakh rupees")).toEqual([100, 100000]);
    // A price after "for" when buying, or "each": money. A count after "for" with no buying: not.
    expect(values("got a dress for 90, tickets 60 each")).toEqual([90, 60]);
    expect(values("dinner for 6 on friday")).toEqual([]);
  });
  it("leaves dates, times, years and small counts alone", () => {
    expect(values("15-17 jan 2027, 4:30pm, 12/01/2027, 2027-01-15, 3x a week, 5 hours")).toEqual([]);
  });
});
