// The person's code: 160 random bits made on the device. Everything else comes from it.
// Shown as nine groups of four in Crockford's alphabet (no I, L, O or U), the last four a checksum,
// so a typo is caught on the device before any request is made.
import type { CodeCheck, KeepCode } from "./types.ts";

const ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"; // pragma: allowlist secret
export const CODE_BYTES = 20;
const DATA = 32; // 160 bits / 5
const CHECK = 4;
const LENGTH = DATA + CHECK;
const LINK_KEY = "keep";

// Bech32's BCH code (BIP-173), truncated to four symbols. Every single and double substitution
// in the 36 symbols, adjacent swaps included, is caught: the test checks all of them.
const GEN = [0x3b6a57b2, 0x26508e6d, 0x1ea119fa, 0x3d4233dd, 0x2a1462b3];
function polymod(values: number[]): number {
  let c = 1;
  for (const v of values) {
    const top = c >>> 25;
    c = ((c & 0x1ffffff) << 5) ^ v;
    for (let i = 0; i < 5; i++) if ((top >>> i) & 1) c ^= GEN[i] as number;
  }
  return c >>> 0;
}
function checksum(data: number[]): number[] {
  const pm = (polymod([...data, 0, 0, 0, 0, 0, 0]) ^ 1) >>> 0;
  return Array.from({ length: CHECK }, (_, i) => (pm >>> (5 * (5 - i))) & 31);
}

function toSymbols(bytes: Uint8Array): number[] {
  const out: number[] = [];
  let acc = 0;
  let bits = 0;
  for (const b of bytes) {
    acc = (acc << 8) | b;
    bits += 8;
    while (bits >= 5) {
      bits -= 5;
      out.push((acc >>> bits) & 31);
    }
    acc &= (1 << bits) - 1;
  }
  return out;
}

function fromSymbols(symbols: number[]): Uint8Array<ArrayBuffer> {
  const out = new Uint8Array(CODE_BYTES);
  let acc = 0;
  let bits = 0;
  let o = 0;
  for (const s of symbols) {
    acc = (acc << 5) | s;
    bits += 5;
    if (bits >= 8) {
      bits -= 8;
      out[o++] = (acc >>> bits) & 255;
    }
    acc &= (1 << bits) - 1;
  }
  return out;
}

const group = (s: string): KeepCode => (s.match(/.{1,4}/g) ?? []).join("-");

/** A new code from the device's own randomness. `seed` is for tests only. */
export function makeCode(seed?: Uint8Array): KeepCode {
  const bytes = seed ?? crypto.getRandomValues(new Uint8Array(CODE_BYTES));
  if (bytes.length !== CODE_BYTES) throw new Error("a code is 20 bytes");
  const data = toSymbols(bytes);
  return group([...data, ...checksum(data)].map((s) => ALPHABET[s]).join(""));
}

/** Reads what someone typed or pasted. Forgiving about case, spaces, dashes and look-alike letters. */
export function checkCode(input: string): CodeCheck {
  const clean = input
    .toUpperCase()
    .replace(/[\s\-_.]/g, "")
    .replace(/O/g, "0")
    .replace(/[IL]/g, "1");
  const symbols: number[] = [];
  for (const ch of clean) {
    const s = ALPHABET.indexOf(ch);
    if (s < 0) return { ok: false, why: "letter" };
    symbols.push(s);
  }
  if (symbols.length < LENGTH) return { ok: false, why: "short" };
  if (symbols.length > LENGTH) return { ok: false, why: "long" };
  const want = checksum(symbols.slice(0, DATA));
  if (want.some((s, i) => s !== symbols[DATA + i])) return { ok: false, why: "typo" };
  return { ok: true, code: group(symbols.map((s) => ALPHABET[s]).join("")) };
}

/** What each problem looks like to the person. */
export const CODE_PROBLEM: Record<Exclude<CodeCheck, { ok: true }>["why"], string> = {
  short: "That code is too short. It has nine groups of four.",
  long: "That code is too long. It has nine groups of four.",
  letter: "That code has a character it never uses. Check for a U or a symbol.",
  typo: "That code doesn’t add up. One character is probably off.",
};

/** The 20 secret bytes. Throws on anything `checkCode` would refuse. */
export function codeBytes(code: KeepCode): Uint8Array<ArrayBuffer> {
  const c = checkCode(code);
  if (!c.ok) throw new Error(`bad code: ${c.why}`);
  const symbols = [...c.code.replace(/-/g, "")].map((ch) => ALPHABET.indexOf(ch));
  return fromSymbols(symbols.slice(0, DATA));
}

/** A link that opens the keep. The code sits after `#`, which browsers never send to a server. */
export function codeToLink(code: KeepCode, origin: string): string {
  const c = checkCode(code);
  if (!c.ok) throw new Error(`bad code: ${c.why}`);
  return `${new URL("/", origin).href}#${LINK_KEY}=${c.code.replace(/-/g, "")}`;
}

/** The code in a link, or in its `#keep=…` part alone. Null when there is none or it doesn’t add up. */
export function linkToCode(link: string): KeepCode | null {
  const hash = link.slice(link.indexOf("#") + 1);
  if (!link.includes("#")) return null;
  const value = new URLSearchParams(hash).get(LINK_KEY);
  if (!value) return null;
  const c = checkCode(value);
  return c.ok ? c.code : null;
}
