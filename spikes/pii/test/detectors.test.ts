import { describe, expect, it } from "vitest";
import { detect, luhnValid, verhoeffValid } from "../src/index.ts";
import { canaries, SENTENCES } from "./fixtures.ts";

describe("checksums", () => {
  it("canary Aadhaar numbers pass Verhoeff and canary cards pass Luhn", () => {
    for (const a of canaries.never_send.aadhaar) expect(verhoeffValid(a)).toBe(true);
    for (const c of canaries.never_send.card) expect(luhnValid(c)).toBe(true);
    expect(verhoeffValid("262169001445")).toBe(false);
    expect(luhnValid("4110739000499718")).toBe(false);
  });
});

describe("detect", () => {
  const expected: Record<string, string> = {
    aadhaar: "aadhaar",
    aadhaar_formatted: "aadhaar",
    pan: "pan",
    card: "card",
    card_formatted: "card",
    ifsc: "ifsc",
    upi: "upi",
    account_number: "account_number",
    vehicle: "vehicle",
    phone: "phone",
    email: "email",
    otp: "otp",
  };
  for (const [group, values] of Object.entries(canaries.never_send)) {
    for (const v of values) {
      it(`finds ${group} ${v.slice(0, 2)}… inside every sentence it appears in`, () => {
        const standalone = new RegExp(`(?<![A-Za-z0-9])${v.replace(/[+]/g, "\\+")}(?![A-Za-z0-9])`);
        const hits = SENTENCES.filter((s) => standalone.test(s));
        expect(hits.length).toBeGreaterThan(0);
        for (const s of hits) {
          const at = s.search(standalone);
          const d = detect(s).find((x) => x.start <= at && x.end >= at + v.length);
          expect(d?.type).toBe(expected[group]);
        }
      });
    }
  }

  it("handles masked Aadhaar and VIDs", () => {
    expect(detect("Aadhaar XXXX XXXX 1444 verified")[0]?.type).toBe("aadhaar_masked");
  });

  it("leaves amounts, dates, brands, epoch timestamps and model ids alone", () => {
    const s = `Rs 1,29,900.00 at Swiggy on 2026-12-15, BESCOM 1870, ts 1765790000000, model claude-haiku-5-5, paise 1299000`;
    expect(detect(s)).toEqual([]);
  });
});
