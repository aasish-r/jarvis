// Never-send detectors. Deterministic, regex + checksum, no dependencies.
// Uses only ES2022 (lookbehind included) so it runs in workerd and browsers.

export type DetectorType =
  | "aadhaar"
  | "aadhaar_masked"
  | "vid"
  | "pan"
  | "card"
  | "ifsc"
  | "upi"
  | "email"
  | "account_number"
  | "vehicle"
  | "phone"
  | "otp"
  | "password";

export interface Detection {
  type: DetectorType;
  start: number;
  end: number;
  /** The exact matched text. */
  value: string;
  /** Canonical form used as the vault identity (digits only, upper case, …). */
  canonical: string;
}

// ---- checksums -------------------------------------------------------------

const VERHOEFF_D = [
  [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
  [1, 2, 3, 4, 0, 6, 7, 8, 9, 5],
  [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
  [3, 4, 0, 1, 2, 8, 9, 5, 6, 7],
  [4, 0, 1, 2, 3, 9, 5, 6, 7, 8],
  [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
  [6, 5, 9, 8, 7, 1, 0, 4, 3, 2],
  [7, 6, 5, 9, 8, 2, 1, 0, 4, 3],
  [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
  [9, 8, 7, 6, 5, 4, 3, 2, 1, 0],
];
const VERHOEFF_P = [
  [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
  [1, 5, 7, 6, 2, 8, 3, 0, 9, 4],
  [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
  [8, 9, 1, 6, 0, 4, 3, 5, 2, 7],
  [9, 4, 5, 3, 1, 2, 6, 8, 7, 0],
  [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
  [2, 7, 9, 3, 8, 0, 6, 4, 1, 5],
  [7, 0, 4, 6, 9, 1, 3, 2, 5, 8],
];

export function verhoeffValid(digits: string): boolean {
  let c = 0;
  const n = digits.length;
  for (let i = 0; i < n; i++) {
    const d = digits.charCodeAt(n - 1 - i) - 48;
    c = VERHOEFF_D[c]?.[VERHOEFF_P[i % 8]?.[d] ?? 0] ?? 0;
  }
  return c === 0;
}

export function luhnValid(digits: string): boolean {
  let sum = 0;
  let dbl = false;
  for (let i = digits.length - 1; i >= 0; i--) {
    let d = digits.charCodeAt(i) - 48;
    if (dbl) {
      d *= 2;
      if (d > 9) d -= 9;
    }
    sum += d;
    dbl = !dbl;
  }
  return sum % 10 === 0;
}

const onlyDigits = (s: string) => s.replace(/\D/g, "");

// Card networks seen in India: Visa 4, Mastercard 51-55 / 2221-2720, Maestro 50/56-58, RuPay 60/65/81/82/508,
// Amex 34/37, Diners 36/38, JCB 35, Discover 6011/64/65. Requiring a plausible IIN keeps
// epoch-millisecond timestamps (start with 1) and random ids out.
function plausibleCardIin(d: string): boolean {
  return /^(2[2-7]|3[4-8]|4|5|6|8[12])/.test(d);
}

// ---- patterns ----------------------------------------------------------------
// Boundaries are "not alphanumeric" rather than \b, because "_" is a word char and
// identifiers inside snake_case or JSON escapes ("\nBQKPR4821K") must still be found.
const NB = "(?<![A-Za-z0-9])";
const NA = "(?![A-Za-z0-9])";
const ND = "(?<!\\d)";
const NDA = "(?!\\d)";

const STATE_CODES =
  "AN|AP|AR|AS|BR|CH|CG|DD|DL|DN|GA|GJ|HR|HP|JK|JH|KA|KL|LA|LD|MP|MH|MN|ML|MZ|NL|OD|OR|PY|PB|RJ|SK|TN|TS|TR|UP|UK|UA|WB";

interface Rule {
  type: DetectorType;
  re: RegExp;
  /** Which capture group holds the identifier (default 0 = whole match). */
  group?: number;
  check?: (value: string) => DetectorType | null;
  canon?: (value: string) => string;
}

const RULES: Rule[] = [
  // Emails before UPI: an email's domain has a dot.
  {
    type: "email",
    re: new RegExp(`${NB}[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\\.[A-Za-z0-9-]+)*\\.[A-Za-z]{2,}${NA}`, "g"),
    canon: (v) => v.toLowerCase(),
  },
  // UPI VPA: handle@psp, psp has no dot (okhdfcbank, ybl, paytm, upi, axl …).
  {
    type: "upi",
    re: new RegExp(`${NB}[A-Za-z0-9._-]{2,256}@[A-Za-z][A-Za-z0-9]{1,63}(?![A-Za-z0-9.@-])`, "g"),
    canon: (v) => v.toLowerCase(),
  },
  // 16-digit groups: card (Luhn) or Aadhaar VID (Verhoeff).
  {
    type: "card",
    re: new RegExp(
      `${ND}(?:\\d{4}[ -]){3}\\d{4}${NDA}|${ND}\\d{4}[ -]\\d{6}[ -]\\d{5}${NDA}|${ND}\\d{13,19}${NDA}`,
      "g",
    ),
    check: (v) => {
      const d = onlyDigits(v);
      if (d.length >= 13 && d.length <= 19 && plausibleCardIin(d) && luhnValid(d)) return "card";
      if (d.length === 16 && /^[2-9]/.test(d) && verhoeffValid(d)) return "vid";
      if (d.length === 12 && /^[2-9]/.test(d) && verhoeffValid(d)) return "aadhaar";
      return null;
    },
    canon: onlyDigits,
  },
  // Aadhaar: 12 digits, first 2-9, Verhoeff. Spaced or dashed forms too.
  {
    type: "aadhaar",
    re: new RegExp(`${ND}[2-9]\\d{3}[ -]?\\d{4}[ -]?\\d{4}${NDA}`, "g"),
    check: (v) => (verhoeffValid(onlyDigits(v)) ? "aadhaar" : null),
    canon: onlyDigits,
  },
  // Masked Aadhaar as printed on e-Aadhaar / bank KYC: XXXX XXXX 1234.
  {
    type: "aadhaar_masked",
    re: new RegExp(`${NB}[Xx*]{4}[ -]?[Xx*]{4}[ -]?\\d{4}${NDA}`, "g"),
    canon: (v) => v.toUpperCase().replace(/[ -]/g, ""),
  },
  {
    type: "pan",
    re: new RegExp(`${NB}[A-Za-z]{3}[ABCFGHJLPTabcfghjlpt][A-Za-z]\\d{4}[A-Za-z]${NA}`, "g"),
    // Lower-case runs like "abcpe1234f" are rare outside PANs; require either all upper or all lower.
    check: (v) => (v === v.toUpperCase() || v === v.toLowerCase() ? "pan" : null),
    canon: (v) => v.toUpperCase(),
  },
  {
    type: "ifsc",
    re: new RegExp(`${NB}[A-Z]{4}0[A-Z0-9]{6}${NA}`, "g"),
    check: (v) => (/\d/.test(v.slice(5)) ? "ifsc" : null),
  },
  // Vehicles: KA05MX4821, KA 05 MX 4821, DL-3C-AS-7654 (Delhi district letter); BH series 22BH4821AA.
  {
    type: "vehicle",
    re: new RegExp(
      `${NB}(?:${STATE_CODES})[ -]?\\d{1,2}[A-Z]?[ -]?[A-Z]{1,3}[ -]?\\d{4}${NA}|${NB}\\d{2}[ -]?BH[ -]?\\d{4}[ -]?[A-Z]{1,2}${NA}`,
      "g",
    ),
    canon: (v) => v.replace(/[ -]/g, "").toUpperCase(),
  },
  // Phones: optional +91 / 91 / 0, then 6-9 and 9 digits, optionally split 5+5.
  {
    type: "phone",
    re: new RegExp(`(?<![\\d+])(?:\\+?91[ -]?|0)?[6-9]\\d{4}[ -]?\\d{5}${NDA}`, "g"),
    canon: (v) => onlyDigits(v).slice(-10),
  },
  // Phones anywhere else: a country code (+44 7700 900123, +1 (415) 555-0123), North American
  // (415) 555-0123, or a national number with a trunk 0 (020 7946 0958). 8 to 15 digits in all.
  {
    type: "phone",
    re: new RegExp(
      `(?<![\\d+])\\+\\d{1,3}[ .-]?(?:\\(\\d{1,4}\\)[ .-]?)?(?:\\d{1,5}[ .-]?){1,4}\\d{2,5}${NDA}` +
        `|(?<![\\d+])\\(\\d{3}\\)[ .-]?\\d{3}[ .-]\\d{4}${NDA}` +
        `|(?<![\\d+/])\\d{3}[.-]\\d{3}[.-]\\d{4}${NDA}` +
        `|(?<![\\d+/,.])0\\d{2,4}[ -]\\d{3,4}[ -]?\\d{3,4}${NDA}`,
      "g",
    ),
    check: (v) => {
      const n = onlyDigits(v).length;
      return n >= 8 && n <= 15 ? "phone" : null;
    },
    canon: onlyDigits,
  },
  // Account numbers only in context: "A/c 50100482193377", "account no: …", "acct …".
  {
    type: "account_number",
    re: /(?:\ba\/c|\bacc(?:oun)?t|\bacct|\bac)(?:[ ._-]?(?:no|number|num))?["':#.\s-]{0,6}(\d{9,18})(?!\d)/gi,
    group: 1,
    canon: onlyDigits,
  },
  // OTPs in context: "OTP: 552901", "OTP 552901".
  {
    type: "otp",
    re: /\b(?:otp|one[- ]time (?:password|code)|verification code|security code|login code)\b(?:\s*(?:is|:|-|=)\s*|\s+)(\d{4,8})(?!\d)/gi,
    group: 1,
  },
  // "The OTP for your login is 552901": a few words between, but no digits, so "OTP ... INR 1299" stays out.
  {
    type: "otp",
    re: /\b(?:otp|one[- ]time (?:password|code)|verification code|security code|login code)\b[^\d\n]{1,48}?\b(?:is|was|:|=)\s*(\d{4,8})(?!\d)/gi,
    group: 1,
  },
  {
    type: "otp",
    re: /(?<!\d)(\d{4,8})(?!\d)\s+is\s+(?:your|the)\s+(?:otp|one[- ]time password|verification code)/gi,
    group: 1,
  },
  // Passwords / PINs in context: "password: hunter2", "my pin is 4821".
  {
    type: "password",
    re: /\b(?:password|passwd|pwd|passcode|pin|mpin|upi pin)\b\s*(?:is|was|:|=|-)\s*["']?([^\s"',;]{3,64})/gi,
    group: 1,
  },
];

const PRIORITY: Record<DetectorType, number> = {
  email: 10,
  upi: 9,
  card: 8,
  vid: 8,
  aadhaar: 8,
  aadhaar_masked: 7,
  account_number: 7,
  pan: 6,
  ifsc: 6,
  vehicle: 5,
  otp: 4,
  password: 4,
  phone: 3,
};

/** Every never-send hit in `text`, non-overlapping, sorted by start. */
export function detect(text: string): Detection[] {
  const raw: Detection[] = [];
  for (const rule of RULES) {
    const re = new RegExp(rule.re.source, rule.re.flags.includes("d") ? rule.re.flags : `${rule.re.flags}d`);
    for (const m of text.matchAll(re)) {
      const g = rule.group ?? 0;
      const value = m[g];
      const span = m.indices?.[g];
      if (value === undefined || !span) continue;
      const type = rule.check ? rule.check(value) : rule.type;
      if (!type) continue;
      raw.push({ type, start: span[0], end: span[1], value, canonical: (rule.canon ?? ((v: string) => v))(value) });
    }
  }
  return resolveOverlaps(raw);
}

/** Keep the longest span; on ties, the higher-priority type. */
export function resolveOverlaps<T extends { start: number; end: number; type: string }>(
  spans: T[],
  priority: (s: T) => number = (s) => PRIORITY[s.type as DetectorType] ?? 0,
): T[] {
  const sorted = [...spans].sort(
    (a, b) => b.end - b.start - (a.end - a.start) || priority(b) - priority(a) || a.start - b.start,
  );
  const kept: T[] = [];
  for (const s of sorted) {
    if (kept.every((k) => s.end <= k.start || s.start >= k.end)) kept.push(s);
  }
  return kept.sort((a, b) => a.start - b.start);
}
