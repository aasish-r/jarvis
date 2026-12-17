// Mail, statements and calendars to items, entirely on the device. No function here may use the network.
import type { Day, Item } from "days";

export interface Letter {
  /** The mail's own id. Kept only to avoid reading it twice. */
  id: string;
  from: string;
  subject: string;
  on: Day;
  text: string;
  html?: string;
  /**
   * The domain the receiving server says signed this mail (DKIM pass in its own `Authentication-Results`).
   * When set, it decides who the sender is, so a look-alike `From` gets nothing. Absent: `from` is believed.
   */
  signedBy?: string;
}

/** One thing a letter, a statement line or a calendar entry says. */
export type Fact = {
  ref: string;
  on: Day;
  source: string;
  /** Set when the reader saw this but is not sure it is the person's own. It becomes a question, never an item. */
  doubt?: string;
} & (
  | { kind: "balance"; account: string; amount: number }
  /**
   * Money out. A refund or a reversal is `spent` with a negative amount, so it cancels what it gives back; `back`
   * says which. `failed` is a payment that did not go through, whose debit will come back: it only cancels the
   * matching debit, and on its own it is nothing.
   */
  | {
      kind: "spent";
      amount: number;
      where: string;
      account?: string;
      sort?: "bill" | "self" | "invest";
      back?: "reversal" | "refund" | "failed";
    }
  | { kind: "income"; amount: number; from: string; account?: string; salary?: boolean }
  /** A bill, EMI or subscription with a date still to come. */
  | { kind: "due"; what: string; amount: number; due: Day; account?: string }
  /** A bill was paid: a card issuer's "payment received", or a bank debit to a card. Clears a matching `due`. */
  | { kind: "paid"; what: string; amount: number; account?: string }
  /** Something booked: travel, a stay, a ticket. */
  | {
      kind: "booking";
      title: string;
      from: Day;
      to: Day;
      amount?: number;
      cancelled?: boolean;
      /** The booking's own code (PNR, confirmation number), so a later cancellation finds it. */
      code?: string;
      /** Set when it takes part of a day (a show, a table): its hours. Absent: it takes the whole days. */
      hours?: number;
      /** What it is, so a stay inside a trip can join it. */
      sort?: "flight" | "train" | "bus" | "stay" | "event" | "car" | "table";
      /** A schedule change: these are the new days. It never brings back a booking that was cancelled. */
      moved?: boolean;
    }
  | {
      kind: "event";
      title: string;
      from: Day;
      to: Day;
      hours: number | null;
      repeats?: { days?: string; at?: number; until?: Day; skip?: Day[] };
    }
);

export type FactKind = Fact["kind"];

/**
 * A mail that looks like money or a booking from a sender who sends those, but that could not be read. Only who,
 * when and what about: never its words, so a screen can say "3 I couldn’t read" and list them.
 */
export interface Unread {
  /** The sender's brand name ("HDFC Bank"), never an address. */
  from: string;
  on: Day;
  about: "money" | "booking";
}

export interface Found {
  /** Ready to merge into the person's weeks. Each carries a `basis`. */
  items: Item[];
  /** Plain counts for the screen: "214 mails looked at, 31 told me something". */
  looked: number;
  used: number;
  /** Mails that looked like money or a booking and could not be read (passed in by the caller from `readMail`). */
  unread: Unread[];
  /** Things it saw but could not be sure of. Shown as questions, never as facts. */
  unsure: {
    fact: Fact;
    why: string;
    /**
     * The kind of answer the question needs. Absent: yes or no, "is this yours?".
     * day: which day of the month it comes. swap: use the bank's figure instead of what the person said.
     * amount: what is in that account now.
     */
    ask?: "day" | "swap" | "amount";
  }[];
}

/** What a bank statement file gave. `why` says, in plain words, why nothing (or less) was read. */
export interface StatementRead {
  facts: Fact[];
  why?: string;
}
