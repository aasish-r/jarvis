import canaries from "../../contracts/canaries.json";
import type { RegistryInput } from "../src/index.ts";

export { canaries };

export const NEVER_SEND: string[] = Object.values(canaries.never_send).flat();
export const NAMES: string[] = [...canaries.pseudonymise.third_party_names, ...canaries.pseudonymise.individual_payee];
export const KEEP: string[] = [...canaries.keep_in_clear.merchant_brands, canaries.keep_in_clear.user_first_name];

export const registry: RegistryInput = {
  entities: [
    { id: "c_rohan", kind: "person", aliases: ["Rohan Iyer", "Rohan"], relation: "friend" },
    { id: "c_priyanka", kind: "person", aliases: ["Priyanka Deshpande", "Priyanka", "Priyu"], relation: "colleague" },
    { id: "c_kavya", kind: "person", aliases: ["Kavya"], relation: "sister" },
    { id: "pay_suresh", kind: "payee", aliases: ["SURESH NAIK", "Suresh Naik"] },
  ],
  keepInClear: KEEP,
};

const n = canaries.never_send;
/** Realistic Indian bank-alert and journal sentences, one per never-send canary. */
export const SENTENCES: string[] = [
  `Your Aadhaar ${n.aadhaar[0]} has been linked to your bank account.`,
  `e-KYC done with Aadhaar no. ${n.aadhaar[1]} on 12-Dec-2026.`,
  `Aadhaar: ${n.aadhaar_formatted[0]} — keep this safe, Meera.`,
  `Income tax: PAN ${n.pan[0]} linked successfully. Refund of Rs 4,200 initiated.`,
  `Rs 1,299.00 spent on HDFC Bank Card ${n.card[0]} at Swiggy on 14-12-26.`,
  `Your RuPay card ${n.card[1]} is blocked as requested.`,
  `Card no ${n.card_formatted[0]} was charged twice by BESCOM.`,
  `NEFT to IFSC ${n.ifsc[0]} credited. Ref 1234.`,
  `Rs 500 debited via UPI to ${n.upi[0]} for chai. Amazon Pay cashback Rs 20.`,
  `A/c ${n.account_number[0]} debited Rs 12,990.00 on 13-Dec.`,
  `Parked the car ${n.vehicle[0]} near Indiranagar metro.`,
  `New car registered as ${n.vehicle[1]}, BH series because of the transfer.`,
  `Call me on ${n.phone[0]} after 6pm.`,
  `Kavya said to ring ${n.phone[1]} about the flat.`,
  `Send the receipts to ${n.email[0]} please.`,
  `${n.otp[0]} is your OTP for txn of Rs 1,299 at Swiggy. Do not share.`,
  `OTP: ${n.otp[0]} — valid for 10 minutes.`,
];

export const JOURNAL = `Dinner with Rohan Iyer and Priyanka Deshpande at Toit. Kavya called later; Meera felt better.
Paid SURESH NAIK Rs 800 for the plumbing. Swiggy order of Rs 432 at 21:10 via Amazon Pay, BESCOM bill Rs 1,870 due 20-Dec.`;

export const SAMPLE_TASK = canaries.sample_task;
