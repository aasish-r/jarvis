import { describe, expect, it } from "vitest";
import { checkCode, codeBytes, codeToLink, linkToCode, makeCode } from "../src/code.ts";

const ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"; // pragma: allowlist secret
const seed = Uint8Array.from({ length: 20 }, (_, i) => (i * 37 + 11) & 255);

describe("the code", () => {
  it("is nine groups of four from an unambiguous alphabet, and gives back its bytes", () => {
    const code = makeCode(seed);
    expect(code).toMatch(/^([0-9A-HJKMNP-TV-Z]{4}-){8}[0-9A-HJKMNP-TV-Z]{4}$/);
    expect(codeBytes(code)).toEqual(seed);
    expect(makeCode()).not.toBe(makeCode());
  });

  it("forgives case, spacing and look-alike letters", () => {
    const code = makeCode(seed);
    const typed = code.toLowerCase().replace(/-/g, " ").replace(/0/g, "o").replace(/1/g, "l");
    expect(checkCode(typed)).toEqual({ ok: true, code });
  });

  it("says what is wrong before anything is sent", () => {
    const code = makeCode(seed).replace(/-/g, "");
    expect(checkCode(code.slice(0, 30))).toEqual({ ok: false, why: "short" });
    expect(checkCode(`${code}A`)).toEqual({ ok: false, why: "long" });
    expect(checkCode(`${code.slice(0, 35)}U`)).toEqual({ ok: false, why: "letter" });
  });

  it("catches every single wrong character and every swap of neighbours", () => {
    const code = makeCode(seed).replace(/-/g, "");
    for (let i = 0; i < code.length; i++) {
      for (const ch of ALPHABET) {
        if (ch === code[i]) continue;
        expect(checkCode(code.slice(0, i) + ch + code.slice(i + 1)).ok).toBe(false);
      }
      if (i + 1 < code.length && code[i] !== code[i + 1]) {
        const swapped = code.slice(0, i) + code[i + 1] + code[i] + code.slice(i + 2);
        expect(checkCode(swapped).ok).toBe(false);
      }
    }
  });

  it("catches every pair of wrong characters", () => {
    // The checksum is linear, so whether an error slips through doesn't depend on the code: one code
    // and every pair of positions with every pair of wrong values covers them all.
    const code = makeCode(new Uint8Array(20)).replace(/-/g, "");
    const chars = [...code];
    let slipped = 0;
    for (let i = 0; i < chars.length; i++) {
      for (let j = i + 1; j < chars.length; j++) {
        for (const a of ALPHABET) {
          if (a === code[i]) continue;
          for (const b of ALPHABET) {
            if (b === code[j]) continue;
            chars[i] = a;
            chars[j] = b;
            if (checkCode(chars.join("")).ok) slipped++;
          }
        }
        chars[i] = code[i] as string;
        chars[j] = code[j] as string;
      }
    }
    expect(slipped).toBe(0);
  }, 30_000);

  it("rides in the link's fragment, which browsers never send", () => {
    const code = makeCode(seed);
    const link = codeToLink(code, "https://jarvis-next.example.workers.dev");
    const url = new URL(link);
    expect(url.pathname + url.search).toBe("/");
    expect(url.hash).toBe(`#keep=${code.replace(/-/g, "")}`);
    expect(linkToCode(link)).toBe(code);
    expect(linkToCode(url.hash)).toBe(code);
    expect(linkToCode("https://jarvis-next.example.workers.dev/")).toBeNull();
    expect(linkToCode(link.replace(/.$/, (c) => (c === "A" ? "B" : "A")))).toBeNull();
  });
});
