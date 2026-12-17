// A bank statement saved as CSV (or tab or semicolon separated) to facts. Columns are found by their names, the
// way Indian banks and generic exports write them. When the columns can't be told apart, nothing is guessed.
import type { Day } from "days";
import { plain } from "./money.ts";
import { nameCase } from "./text.ts";
import type { Fact, StatementRead } from "./types.ts";

/** Split CSV text into rows, honouring quotes. */
export function parseCsv(text: string): string[][] {
  const t = text.replace(/^\ufeff/, "").replace(/\r\n?/g, "\n");
  const firstLines = t.split("\n").slice(0, 30).join("\n");
  const count = (c: string) => (firstLines.match(new RegExp(c === "\t" ? "\\t" : `\\${c}`, "g")) ?? []).length;
  const sep = ["\t", ";", "|", ","].map((c) => [c, count(c)] as const).sort((a, b) => b[1] - a[1])[0]?.[0] ?? ",";
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = "";
  let q = false;
  for (let i = 0; i < t.length; i++) {
    const c = t[i] as string;
    if (q) {
      if (c === '"' && t[i + 1] === '"') {
        cell += '"';
        i++;
      } else if (c === '"') q = false;
      else cell += c;
    } else if (c === '"' && cell.trim() === "") {
      q = true;
      cell = "";
    } else if (c === sep) {
      row.push(cell.trim());
      cell = "";
    } else if (c === "\n") {
      row.push(cell.trim());
      rows.push(row);
      row = [];
      cell = "";
    } else cell += c;
  }
  if (cell || row.length) {
    row.push(cell.trim());
    rows.push(row);
  }
  return rows.filter((r) => r.some((c) => c !== ""));
}

type Role = "date" | "text" | "debit" | "credit" | "amount" | "side" | "balance" | "ref" | "value";
const ROLES: [Role, RegExp][] = [
  ["value", /^value\s*(?:dt|date)$/i],
  [
    "date",
    /^(?:txn\.?\s*|tran\.?\s*|transaction\s*|posting\s*|book(?:ing)?\s*)?(?:date|dt)\.?$|^date\s+of\s+transaction$/i,
  ],
  [
    "debit",
    /^(?:withdrawal|debit|dr|withdrawals|debits|paid\s+out|money\s+out|out)\b(?:\s*(?:amt|amount))?\.?(?:\s*\((?:inr|rs\.?|₹)\s*\))?$|^withdrawal\s+amount/i,
  ],
  [
    "credit",
    /^(?:deposit|credit|cr|deposits|credits|paid\s+in|money\s+in|in)\b(?:\s*(?:amt|amount))?\.?(?:\s*\((?:inr|rs\.?|₹)\s*\))?$|^deposit\s+amount/i,
  ],
  ["balance", /\b(?:balance|bal)\b/i],
  ["side", /^(?:dr\s*\/\s*cr|cr\s*\/\s*dr|type|debit\s*\/\s*credit|txn\s*type)$/i],
  ["amount", /^(?:amount|amt|transaction\s+amount|txn\s+amount)\.?(?:\s*\((?:inr|rs\.?|₹)\s*\))?$/i],
  ["text", /narration|description|particulars|remarks|details|transaction\s+remarks|payee|merchant/i],
  ["ref", /ref|chq|cheque/i],
];

function roles(header: string[]): Map<Role, number> {
  const out = new Map<Role, number>();
  header.forEach((h, i) => {
    const name = h.replace(/\s+/g, " ").trim();
    for (const [role, re] of ROLES) {
      if (!re.test(name)) continue;
      // A second balance column is the Dr/Cr marker some banks put beside it.
      if (out.has(role)) {
        if (role === "side" || (role !== "balance" && role !== "ref")) continue;
        break;
      }
      out.set(role, i);
      break;
    }
  });
  return out;
}

const DMY = /^(\d{1,2})[-/. ](\d{1,2}|[A-Za-z]{3,9})[-/. ,]+(\d{2,4})(?:\s.*)?$/;
const YMD = /^(\d{4})-(\d{1,2})-(\d{1,2})(?:[T\s].*)?$/;
const MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];

function make(y: number, m: number, d: number): Day | null {
  if (m < 1 || m > 12 || d < 1 || d > 31) return null;
  const t = new Date(Date.UTC(y, m - 1, d));
  return t.getUTCMonth() === m - 1 ? t.toISOString().slice(0, 10) : null;
}

/** Day first unless the file itself shows months first (a second part above 12 somewhere). */
function dateReader(cells: string[]): ((s: string) => Day | null) | null {
  let dayFirst = 0;
  let monthFirst = 0;
  for (const c of cells) {
    const m = DMY.exec(c.trim());
    if (!m || /[a-z]/i.test(m[2] ?? "")) continue;
    if (Number(m[1]) > 12) dayFirst++;
    if (Number(m[2]) > 12) monthFirst++;
  }
  if (dayFirst && monthFirst) return null;
  const mdy = monthFirst > 0;
  return (s) => {
    const t = s.trim();
    const iso = YMD.exec(t);
    if (iso) return make(Number(iso[1]), Number(iso[2]), Number(iso[3]));
    const m = DMY.exec(t);
    if (!m) return null;
    const y = (m[3] ?? "").length === 2 ? 2000 + Number(m[3]) : Number(m[3]);
    const mid = m[2] ?? "";
    if (/[a-z]/i.test(mid)) return make(y, MONTHS.indexOf(mid.slice(0, 3).toLowerCase()) + 1, Number(m[1]));
    return mdy ? make(y, Number(m[1]), Number(mid)) : make(y, Number(mid), Number(m[1]));
  };
}

const SELF = /\b(?:self|own\s+a\/?c|sweep|fixed\s+deposit|\bfd\b|recurring\s+deposit)\b/i;
const CARD_PAY = /\b(?:credit\s*card|cc\s*(?:bill|payment)|card\s*(?:bill|payment)|cred\s*club)\b/i;
const INVEST =
  /\b(?:sip|mutual\s+fund|zerodha|groww|kuvera|indmoney|upstox|iccl|indian\s+clearing|clearing\s+corp|\bamc\b|nps)\b/i;
const BILL = /\b(?:emi|loan|insurance|premium|electricity|broadband|bbps|postpaid|rent)\b/i;
const SALARY = /\b(?:sal(?:ary)?|payroll)\b/i;

/** The payee in a narration: "UPI/123456/RAVI S/ravi@okicici" to "Ravi S". */
function payee(text: string): string {
  const parts = text
    .split(/[/|]|-(?=[A-Z])/)
    .map((p) => p.trim())
    .filter(Boolean);
  const named = parts.filter(
    (p) =>
      /[a-z]{3}/i.test(p) &&
      !/@/.test(p) &&
      !/^(?:upi|neft|imps|rtgs|ach|nach|pos|ecom|atm|bil|inb|mb|ib|cr|dr|payment|p2a|p2m)$/i.test(p) &&
      !/^[A-Z]{4}0[A-Z0-9]{6}$/.test(p),
  );
  return nameCase((named[0] ?? text).replace(/\s+/g, " ").slice(0, 40).trim());
}

export interface StatementOptions {
  /** A stable name for this file, so reading it twice never doubles a payment. */
  ref?: string;
  /** What to call the account ("HDFC Bank account ••4821"). */
  account?: string;
}

/** A statement export to payments, money in and the closing balance. */
export function readStatement(csvText: string, opts: StatementOptions = {}): StatementRead {
  const rows = parseCsv(csvText);
  const at = rows.findIndex((r) => {
    const m = roles(r);
    return m.has("date") && (m.has("amount") || (m.has("debit") && m.has("credit")));
  });
  if (at < 0) return { facts: [], why: "I couldn’t find the date and amount columns in this file." };
  const header = rows[at] as string[];
  const cols = roles(header);
  const body = rows.slice(at + 1).filter((r) => r.length >= Math.min(header.length, 3));
  const dateCol = cols.get("date") as number;
  const readDate = dateReader(body.map((r) => r[dateCol] ?? ""));
  if (!readDate) return { facts: [], why: "The dates in this file could be day-first or month-first, so I left them." };
  const account = opts.account ?? "Statement";
  const source = `${account.replace(/ ••\d+$/, "")} statement`;
  const ref = opts.ref ?? "statement";
  const facts: Fact[] = [];
  let unread = 0;
  let lastBalance: { on: Day; amount: number; row: number } | null = null;
  body.forEach((r, i) => {
    const on = readDate(r[dateCol] ?? "");
    if (!on) {
      // Footer lines ("Opening balance", totals) have no date: they are not payments.
      return;
    }
    const text = r[cols.get("text") ?? -1] ?? "";
    let amount: number | null = null;
    if (cols.has("debit") && cols.has("credit")) {
      const dr = plain(r[cols.get("debit") as number] ?? "") ?? 0;
      const cr = plain(r[cols.get("credit") as number] ?? "") ?? 0;
      if (dr && cr) {
        unread++;
        return;
      }
      amount = cr ? Math.abs(cr) : dr ? -Math.abs(dr) : null;
    } else {
      const a = plain(r[cols.get("amount") as number] ?? "");
      const side = (r[cols.get("side") ?? -1] ?? "").trim().toLowerCase();
      if (a === null) amount = null;
      else if (cols.has("side")) {
        if (/^(?:dr|d|debit|withdrawal)\.?$/.test(side)) amount = -Math.abs(a);
        else if (/^(?:cr|c|credit|deposit)\.?$/.test(side)) amount = Math.abs(a);
        else amount = null;
      } else amount = a;
    }
    if (amount === null || amount === 0) {
      if ((r[cols.get("amount") ?? cols.get("debit") ?? -1] ?? "").trim()) unread++;
      return;
    }
    const base = { ref: `${ref}#${i}`, on, source, account };
    if (amount > 0) {
      if (!SELF.test(text))
        facts.push({
          ...base,
          kind: "income",
          amount,
          from: SALARY.test(text) ? "Salary" : payee(text) || "Money in",
          ...(SALARY.test(text) ? { salary: true } : {}),
        });
    } else if (CARD_PAY.test(text)) facts.push({ ...base, kind: "paid", what: "Card bill", amount: -amount });
    else {
      const sort = SELF.test(text) ? "self" : INVEST.test(text) ? "invest" : BILL.test(text) ? "bill" : undefined;
      facts.push({
        ...base,
        kind: "spent",
        amount: -amount,
        where: payee(text) || "Payment",
        ...(sort ? { sort } : {}),
      });
    }
    if (cols.has("balance")) {
      const b = plain(r[cols.get("balance") as number] ?? "");
      if (b !== null && (!lastBalance || on > lastBalance.on || (on === lastBalance.on && i > lastBalance.row)))
        lastBalance = { on, amount: b, row: i };
    }
  });
  if (!facts.length) return { facts: [], why: "I found the columns but no payments I could read." };
  const lb = lastBalance as { on: Day; amount: number; row: number } | null;
  // Rows newest-first or oldest-first: the balance on the latest day is the closing one either way.
  if (lb && lb.amount >= 0)
    facts.push({ ref: `${ref}#balance`, on: lb.on, source, kind: "balance", account, amount: lb.amount });
  return unread ? { facts, why: `${unread} line${unread > 1 ? "s" : ""} I couldn’t read were left out.` } : { facts };
}
