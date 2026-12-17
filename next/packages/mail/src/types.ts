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
}

/** One thing a letter, a statement line or a calendar entry says. */
export type Fact = { ref: string; on: Day; source: string } & (
  | { kind: "balance"; account: string; amount: number }
  | { kind: "spent"; amount: number; where: string; account?: string }
  | { kind: "income"; amount: number; from: string; account?: string }
  /** A bill, EMI or subscription with a date still to come. */
  | { kind: "due"; what: string; amount: number; due: Day }
  /** Something booked: travel, a stay, a ticket. */
  | { kind: "booking"; title: string; from: Day; to: Day; amount?: number; cancelled?: boolean }
  | {
      kind: "event";
      title: string;
      from: Day;
      to: Day;
      hours: number | null;
      repeats?: { days?: string; at?: number; until?: Day };
    }
);

export interface Found {
  /** Ready to merge into the person's weeks. Each carries a `basis`. */
  items: Item[];
  /** Plain counts for the screen: "214 mails looked at, 31 told me something". */
  looked: number;
  used: number;
  /** Things it saw but could not be sure of. Shown as questions, never as facts. */
  unsure: { fact: Fact; why: string }[];
}
