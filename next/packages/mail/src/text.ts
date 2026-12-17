// Text as the readers see it: one spelling per value, no invisible tricks, no quoted replies, no footers.

const INVISIBLE = /[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]/g;
/** The zero of each decimal digit block a mail from India may use. Full-width digits are folded by NFKC. */
const ZEROS = [0x0660, 0x06f0, 0x0966, 0x09e6, 0x0a66, 0x0ae6, 0x0b66, 0x0be6, 0x0c66, 0x0ce6, 0x0d66, 0x0e50];

export function normalize(text: string): string {
  return text
    .replace(INVISIBLE, "")
    .normalize("NFKC")
    .replace(/\p{Nd}/gu, (c) => {
      const cp = c.codePointAt(0) ?? 0;
      if (cp < 0x80) return c;
      const zero = ZEROS.find((z) => cp >= z && cp <= z + 9);
      return zero === undefined ? c : String(cp - zero);
    })
    .replace(/\r\n?/g, "\n");
}

const FORWARD_MARK =
  /^[ \t>]*(?:-{2,}\s*Forwarded message\s*-{2,}|-{2,}\s*Original Message\s*-{2,}|Begin forwarded message:)\s*$/im;

/** A forwarded mail: the inner sender and the inner text, or null when this was not forwarded. */
export function forwarded(subject: string, text: string): { from: string; text: string } | null {
  const mark = FORWARD_MARK.exec(text);
  const fwdSubject = /^\s*(?:fwd?|fw)\s*:/i.test(subject);
  if (!mark && !fwdSubject) return null;
  const rest = mark ? text.slice(mark.index + mark[0].length) : text;
  const from = /^[ \t>]*From:\s*(.+)$/im.exec(rest)?.[1]?.trim() ?? "";
  // The inner headers end at the first blank line after them.
  const head = /^[ \t>]*(?:From|Date|Sent|Subject|To|Cc):.*$/gim;
  let end = 0;
  for (const m of rest.matchAll(head)) end = (m.index ?? 0) + m[0].length;
  const body = rest
    .slice(end)
    .split("\n")
    .map((l) => l.replace(/^[ \t]*>[ \t]?/, ""))
    .join("\n");
  return { from, text: body };
}

const QUOTED_REPLY = /^\s*(?:On .{5,160} wrote:|-{2,}\s*Original Message\s*-{2,}|From: .+@.+)\s*$/im;

/** Footers and safety lines never carry a transaction, and "never share your OTP" must not read as an OTP mail. */
const BOILERPLATE =
  /unsubscribe|disclaimer|this (?:is a|e-?mail is) (?:system|computer|an automatically)|auto-?generated|do not reply|please don.?t reply|confidential|privileged|intended (?:only )?for the (?:addressee|recipient)|never (?:share|disclose|ask|call)|do not (?:share|disclose)|will never|beware|download (?:the|our) app|follow us|privacy policy|terms (?:and|&) conditions|all rights reserved|©|view (?:it )?in (?:your )?browser|registered office|\bCIN\b|report (?:it )?(?:to us )?(?:if|in case)|if (?:this|the) transaction (?:was|is) not (?:done|initiated|made) by you|not you\?|call (?:us|our)|customer care/i;

const ABBREV =
  /(?:\b(?:rs|no|ltd|pvt|dr|mr|mrs|ms|avl|avbl|bal|ref|txn|amt|acct|inr|st|nos|info|vpa|upi|smt|co|inc|jr|sr|approx|e\.g|i\.e|viz|a\/c|dt|vs|min|max|stn|jn|jct)\.)$/i;

/** Lines, each split into sentences, without splitting after "Rs." or "A/c No.". */
export function sentences(text: string): string[] {
  const out: string[] = [];
  for (const line of text.split("\n")) {
    let start = 0;
    for (const m of line.matchAll(/[.!?]\s+(?=[A-Z₹])/g)) {
      const at = (m.index ?? 0) + 1;
      if (ABBREV.test(line.slice(Math.max(0, at - 8), at))) continue;
      out.push(line.slice(start, at).trim());
      start = at;
    }
    out.push(line.slice(start).trim());
  }
  return out.filter(Boolean);
}

/** The text worth reading: quoted replies and boilerplate removed. */
export function body(text: string): string {
  let t = text;
  const reply = QUOTED_REPLY.exec(t);
  if (reply) t = t.slice(0, reply.index);
  const kept: string[] = [];
  for (const line of t.split("\n")) {
    if (/^\s*>/.test(line)) continue;
    const s = sentences(line).filter((x) => !BOILERPLATE.test(x));
    if (s.length) kept.push(s.join(" "));
  }
  return kept.join("\n").trim();
}

/** An OTP mail is never a payment, whatever amount it names. Checked on the raw text, before footers go. */
export function isOtp(text: string): boolean {
  const code =
    /\b(?:OTP|one[- ]time (?:password|pin)|verification code|security code)\b[^.\n]{0,60}?\b\d{4,8}\b|\b\d{4,8}\b[^.\n]{0,30}?\b(?:is (?:your|the) )?(?:OTP|one[- ]time password)\b/i;
  // Safety lines ("never share your OTP, call 1800…") sit in genuine alerts, so they are dropped first.
  const content = text
    .split(/\n|(?<=[.!?])\s+/)
    .filter((s) => !BOILERPLATE.test(s))
    .join("\n");
  return code.test(content) || /\bOTP\b|one[- ]time (?:password|pin)/i.test(content);
}

export const domainOf = (address: string): string => {
  const m = /@([a-z0-9.-]+)/i.exec(address);
  return (m?.[1] ?? "").toLowerCase().replace(/\.+$/, "");
};

/** Plain title case for names written in capitals ("KSR BENGALURU" to "Ksr Bengaluru" is wrong, so short words stay). */
export function nameCase(s: string): string {
  const t = s.replace(/\s+/g, " ").trim();
  if (t !== t.toUpperCase()) return t;
  return t
    .toLowerCase()
    .split(" ")
    .map((w) => (w.length <= 3 && /^[a-z]+$/.test(w) && !/[aeiou]/.test(w) ? w.toUpperCase() : w))
    .map((w) => w.replace(/^[a-z]/, (c) => c.toUpperCase()))
    .join(" ");
}
