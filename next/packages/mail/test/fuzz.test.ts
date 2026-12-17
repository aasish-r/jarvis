// Mail is written by strangers. Whatever it holds, reading must not throw, hang, or show hidden markup.
import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import { htmlToText, readEml, readIcs, readLetter, readStatement } from "../src/index.ts";

const bits = [
  "Rs ",
  "INR ",
  "₹",
  "1,",
  "23,",
  "456",
  ".00",
  " debited ",
  " credited ",
  " a/c ",
  "XX4821 ",
  "card ending ",
  " on ",
  "12-12-26",
  " Avl Bal ",
  "<td>",
  "</td>",
  "<tr>",
  "<p>",
  "<script>",
  "</script>",
  "<div style='display:none'>",
  "</div>",
  "&#8377;",
  "&amp;",
  " to VPA ",
  "@ok",
  " PNR ",
  "6E 2134 ",
  "BLR → GOI ",
  "Check-in: ",
  "15 Jan 2027",
  "\n",
  ". ",
  "Total Amount Due ",
  "Minimum Amount Due ",
  "Due Date ",
];
const junk = fc
  .array(fc.oneof(fc.constantFrom(...bits), fc.string({ maxLength: 8 })), { maxLength: 200 })
  .map((a) => a.join(""));

describe("reading strangers' mail", () => {
  it("never throws, and never shows a script or hidden text", async () => {
    await fc.assert(
      fc.property(junk, (s) => {
        const html = `<p>visible</p><script>SECRET1</script><div hidden>SECRET2</div>${s}`;
        const t = htmlToText(html);
        expect(t).not.toContain("SECRET1");
        expect(t).not.toContain("SECRET2");
        readLetter({ id: "f", from: "x <a@hdfcbank.net>", subject: "s", on: "2026-12-17", text: s, html: s });
        readLetter({ id: "g", from: "x <a@goindigo.in>", subject: s.slice(0, 40), on: "2026-12-17", text: s });
        readIcs(s);
        readStatement(s);
        readEml(s);
      }),
      { numRuns: 300 },
    );
  });

  it("reads a very large, repetitive mail quickly", () => {
    const parts = [
      "Rs 1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1 ".repeat(2000),
      "at at at at at at at at at ".repeat(4000),
      "<td><td><td><td>".repeat(10000),
      "a/c a/c a/c XX XX XX ".repeat(4000),
      "15 Jan 15 Jan 15 Jan 2027 ".repeat(3000),
      "<a href='".repeat(5000),
      `${"<div>".repeat(20000)}text${"</span>".repeat(20000)}`,
      `<div itemscope itemtype="http://schema.org/LodgingReservation">${"<td><span itemprop='name'>x".repeat(8000)}`,
      "<style>a{}</style><title>t</title>".repeat(20000),
    ];
    for (const p of parts) {
      const t0 = performance.now();
      readLetter({ id: "big", from: "x <a@hdfcbank.net>", subject: "s", on: "2026-12-17", text: p, html: p });
      expect(performance.now() - t0).toBeLessThan(1500);
    }
  });
});
