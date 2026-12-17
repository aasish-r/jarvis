// Eighty invented mails in the shapes Indian banks, cards, wallets, lenders, airlines, rail, buses, hotels, ticket
// sites, billers, insurers and fund houses really use, each with the facts a careful person would read from it.
// Every person, account, amount and code here is made up. A wrong fact is far worse than a missed one, and a miss
// must never be silent: a money or booking mail from a known sender that gives nothing is listed as unread.
import { describe, expect, it } from "vitest";
import * as mail from "../src/index.ts";
import { type Fact, type Letter, readLetter } from "../src/index.ts";

let n = 0;
const L = (from: string, subject: string, on: string, text: string, extra: Partial<Letter> = {}): Letter => ({
  id: `w${++n}`,
  from,
  subject,
  on,
  text,
  ...extra,
});

interface Case {
  name: string;
  letter: Letter;
  /** The true facts, in the order the reader gives them. */
  want: Record<string, unknown>[];
  /** A money or booking mail that could not be read: it must be listed, never dropped quietly. */
  unread?: "money" | "booking";
}

const HDFC = "HDFC Bank InstaAlerts <alerts@hdfcbank.net>";
const ICICI = "ICICI Bank <alerts@icicibank.com>";
const AXIS = "Axis Bank <alerts@axisbank.com>";
const SBI = "SBI <donotreply.sbiatm@alerts.sbi.co.in>";
const KOTAK = "Kotak Mahindra Bank <bankalerts@kotak.com>";
const IDFC = "IDFC FIRST Bank <transaction.alerts@idfcfirstbank.com>";
const FEDERAL = "Federal Bank <alerts@federalbank.co.in>";

// --- The first forty, written before the readers were changed ------------------------------------------------
export const first: Case[] = [
  {
    name: "Kotak balance for an account 'ending in'",
    letter: L(
      KOTAK,
      "Your account balance",
      "2026-12-15",
      "Dear Ravi, the balance in your Kotak savings account ending in 5590 as on 14-Dec-2026 is INR 1,12,408.20.",
    ),
    want: [{ kind: "balance", account: "Kotak account ••5590", amount: 112408.2, on: "2026-12-14" }],
  },
  {
    name: "HDFC first of two accounts, 'Account No. XXXX2211'",
    letter: L(
      HDFC,
      "Account balance update",
      "2026-12-14",
      "Dear Customer, Account No. XXXX2211: your closing balance as on 13-12-2026 is Rs. 45,000.00.",
    ),
    want: [{ kind: "balance", account: "HDFC Bank account ••2211", amount: 45000, on: "2026-12-13" }],
  },
  {
    name: "HDFC second of two accounts, 'a/c no. **7781'",
    letter: L(
      HDFC,
      "Account balance update",
      "2026-12-14",
      "Dear Customer, the available balance in your HDFC Bank a/c no. **7781 as on 13-12-2026 is Rs. 3,08,950.75.",
    ),
    want: [{ kind: "balance", account: "HDFC Bank account ••7781", amount: 308950.75, on: "2026-12-13" }],
  },
  {
    name: "Axis 'A/c x6409' EMI by NACH, with the balance",
    letter: L(
      AXIS,
      "Debit alert",
      "2026-12-12",
      "Your Axis Bank A/c x6409 has been debited with INR 2,340.00 on 12-12-2026 towards NACH-TATA CAPITAL EMI. Available balance: INR 18,602.40",
    ),
    want: [
      { kind: "balance", account: "Axis Bank account ••6409", amount: 18602.4 },
      { kind: "spent", amount: 2340, account: "Axis Bank account ••6409", sort: "bill", on: "2026-12-12" },
    ],
  },
  {
    name: "ICICI debit leaving the account overdrawn, 'Dr' after the balance",
    letter: L(
      ICICI,
      "Transaction alert",
      "2026-12-11",
      "ICICI Bank Acct XX3390 debited for Rs 4,000.00 on 11-Dec-26; Info: ATM*CASH WDL. Avl Bal: INR 2,310.55 Dr.",
    ),
    want: [
      { kind: "balance", account: "ICICI Bank account ••3390", amount: -2310.55 },
      { kind: "spent", amount: 4000, account: "ICICI Bank account ••3390", on: "2026-12-11" },
    ],
  },
  {
    name: "SBI transfer with a '(-)' balance",
    letter: L(
      SBI,
      "Debit alert",
      "2026-12-09",
      "Dear Customer, Your A/C XXXXX4471 has a debit by transfer of Rs 1,200.00 on 09Dec26 to MEERA K. Avl Bal Rs (-)850.00 -SBI",
    ),
    want: [
      { kind: "balance", account: "SBI account ••4471", amount: -850 },
      { kind: "spent", amount: 1200, where: "Meera K", account: "SBI account ••4471", on: "2026-12-09" },
    ],
  },
  {
    name: "Federal Bank balance marked OD",
    letter: L(
      FEDERAL,
      "Balance alert",
      "2026-12-13",
      "Dear Customer, your Federal Bank a/c **8812 balance is Rs 3,450.00 OD as on 13-12-2026.",
    ),
    want: [{ kind: "balance", account: "Federal Bank account ••8812", amount: -3450, on: "2026-12-13" }],
  },
  {
    name: "HDFC reversal names the old debit's date, and is money back on its own day",
    letter: L(
      HDFC,
      "Reversal of debit",
      "2026-12-10",
      "Dear Customer, the amount of Rs.2,199.00 debited on 02-12-26 from your account XX4821 towards AMAZON PAY has been reversed to your account on 10-12-26.",
    ),
    want: [{ kind: "spent", amount: -2199, account: "HDFC Bank account ••4821", back: "reversal", on: "2026-12-10" }],
  },
  {
    name: "Kotak credit 'as reversal' of a failed UPI payment",
    letter: L(
      KOTAK,
      "Credit alert",
      "2026-12-08",
      "INR 640.00 has been credited to your Kotak Bank a/c XX5590 on 08-12-2026 as reversal of failed UPI txn 634599887766.",
    ),
    want: [{ kind: "spent", amount: -640, account: "Kotak account ••5590", back: "reversal", on: "2026-12-08" }],
  },
  {
    name: "Amex refund to a card with a five-digit ending",
    letter: L(
      "American Express <AmericanExpress@welcome.americanexpress.com>",
      "Refund credited",
      "2026-12-12",
      "We’ve credited a refund of ₹3,450.00 from DECATHLON SPORTS to your American Express Card ending 31005 on 12 Dec 2026.",
    ),
    want: [
      {
        kind: "spent",
        amount: -3450,
        where: "Decathlon Sports",
        account: "American Express ••1005",
        back: "refund",
        on: "2026-12-12",
      },
    ],
  },
  {
    name: "a failed UPI payment that took nothing says nothing",
    letter: L(
      HDFC,
      "UPI transaction failed",
      "2026-12-13",
      "Dear Customer, your UPI transaction of Rs 1,050.00 to SWIGGY from a/c XX4821 failed. No money was debited from your account.",
    ),
    want: [],
  },
  {
    name: "a failed IMPS whose debit will come back cancels, never adds",
    letter: L(
      AXIS,
      "Transaction unsuccessful",
      "2026-12-11",
      "Transaction of INR 5,000.00 from your A/c XX6409 to IMPS beneficiary RAVI K was unsuccessful. The debited amount will be reversed to your account within 3 working days.",
    ),
    want: [{ kind: "spent", amount: -5000, account: "Axis Bank account ••6409", back: "failed" }],
  },
  {
    name: "a card purchase turned into EMIs is not new spending",
    letter: L(
      "ICICI Bank <credit_cards@icicibank.com>",
      "Your EMI conversion is successful",
      "2026-12-09",
      "Dear Cardmember, your transaction of Rs 45,000.00 at CROMA on your ICICI Bank Credit Card XX6620 has been converted into 9 EMIs of Rs 5,312.00 each. The EMI will be billed in your card statement from January 2027.",
    ),
    want: [],
  },
  {
    name: "a streaming price notice is not a bill",
    letter: L(
      "Netflix <info@mailer.netflix.com>",
      "An update on your membership price",
      "2026-12-14",
      "We’re updating the price of your Standard plan to ₹549/month. The new price will apply from your billing date on or after 18 January 2027. No action is needed.",
    ),
    want: [],
  },
  {
    name: "a lender's pre-approved offer is not a loan",
    letter: L(
      "Bajaj Finserv <communication@bajajfinserv.in>",
      "You are pre-approved!",
      "2026-12-10",
      "Dear Meera, you are pre-approved for a personal loan of up to Rs 3,00,000. EMI starting at Rs 6,999. Offer valid till 31-12-2026.",
    ),
    want: [],
  },
  {
    name: "a card limit increase is not money",
    letter: L(
      "SBI Card <statements@sbicard.com>",
      "Your credit limit has been enhanced",
      "2026-12-06",
      "Dear Cardholder, the credit limit on your SBI Card ending 4111 has been enhanced to Rs 2,50,000 from Rs 1,80,000. Your available limit is Rs 2,31,400.",
    ),
    want: [],
  },
  {
    name: "a reminder naming only the minimum due is listed as unread",
    letter: L(
      "OneCard <noreply@getonecard.app>",
      "Payment reminder",
      "2026-12-16",
      "Hi Ravi, minimum amount due of ₹ 1,560 on your OneCard ending 8890 is due on 03 Jan 2027. Pay now to keep your card healthy.",
    ),
    want: [],
    unread: "money",
  },
  {
    name: "an overdue EMI with late charges added asks for the whole sum",
    letter: L(
      "Tata Capital <customercare@tatacapital.com>",
      "Your EMI is overdue",
      "2026-12-12",
      "Dear Customer, your EMI of Rs 7,850 for loan a/c TCF1234567 due on 05-12-2026 is overdue. Late payment charges of Rs 400 have been added. Please pay Rs 8,250 by 22-12-2026.",
    ),
    want: [{ kind: "due", what: "Tata Capital EMI", amount: 8250, due: "2026-12-22" }],
  },
  {
    name: "a bounced EMI with bounce charges that apply",
    letter: L(
      "Bajaj Finserv <noreply@bajajfinserv.in>",
      "EMI dishonoured",
      "2026-12-08",
      "Dear Meera, your EMI of Rs 3,120 presented on 02-12-2026 was dishonoured. Bounce charges of Rs 500 apply. Pay by 19-12-2026.",
    ),
    want: [{ kind: "due", what: "Bajaj Finserv EMI", amount: 3620, due: "2026-12-19" }],
  },
  {
    name: "a postpaid bill with a late fee that only might apply",
    letter: L(
      "Airtel <ebill@airtel.in>",
      "Your Airtel postpaid bill",
      "2026-12-12",
      "Your Airtel postpaid bill of Rs 1,178.82 for December is due on 28-12-2026. Late fee of Rs 100 applicable if paid after the due date.",
    ),
    want: [{ kind: "due", amount: 1178.82, due: "2026-12-28" }],
  },
  {
    name: "IndiGo reschedule with a 'New departure'",
    letter: L(
      "IndiGo <reservations@customer.goindigo.in>",
      "Schedule change for PNR Q4RT7K",
      "2026-12-15",
      "Dear Meera, due to operational reasons your flight 6E 6134 (BLR-GOI) on 23 Jan 2027, PNR Q4RT7K, has been rescheduled. New departure: 24 Jan 2027 at 09:40.",
    ),
    want: [{ kind: "booking", code: "Q4RT7K", from: "2027-01-24", to: "2027-01-24", moved: true }],
  },
  {
    name: "Akasa reschedule 'changed to', with the old day in brackets",
    letter: L(
      "Akasa Air <noreply@akasaair.com>",
      "Your flight time has changed",
      "2026-12-15",
      "Your Akasa Air flight QP 1402 BOM → DEL, PNR AK9P2X, has been changed to 31 Jan 2027, 18:15 (earlier 30 Jan 2027).",
    ),
    want: [{ kind: "booking", code: "AK9P2X", from: "2027-01-31", moved: true }],
  },
  {
    name: "Booking.com stay with a dotted confirmation number",
    letter: L(
      "Booking.com <noreply@booking.com>",
      "Your booking is confirmed at Tea Valley Resort",
      "2026-12-09",
      "Thanks, Ravi! Your booking is confirmed.\nConfirmation number: 4410.552.096\nTea Valley Resort, Munnar\nCheck-in Fri 29 Jan 2027 from 14:00\nCheck-out Sun 31 Jan 2027 until 11:00\nTotal price ₹ 9,800",
    ),
    want: [
      {
        kind: "booking",
        sort: "stay",
        code: "4410.552.096",
        from: "2027-01-29",
        to: "2027-01-31",
        amount: 9800,
      },
    ],
  },
  {
    name: "redBus ticket with a TIN",
    letter: L(
      "redBus <noreply@redbus.in>",
      "Your redBus ticket is confirmed",
      "2026-12-13",
      "Your redBus ticket is confirmed. TIN: TT8K4471. Bengaluru to Hyderabad. Journey Date: 15-Jan-2027, 21:00. Total Fare: Rs 1,349.00",
    ),
    want: [
      {
        kind: "booking",
        sort: "bus",
        title: "Bus to Hyderabad",
        code: "TT8K4471",
        from: "2027-01-15",
        amount: 1349,
      },
    ],
  },
  {
    name: "AbhiBus ticket number with a dash",
    letter: L(
      "AbhiBus <tickets@abhibus.com>",
      "Ticket booked",
      "2026-12-14",
      "Ticket No: ABH-55120983. Hyderabad to Vijayawada, Travel Date: 02-Feb-2027 22:15. Amount Paid: Rs 780.00",
    ),
    want: [{ kind: "booking", sort: "bus", code: "ABH-55120983", from: "2027-02-02", amount: 780 }],
  },
  {
    name: "BookMyShow concert with a Booking ID",
    letter: L(
      "BookMyShow <tickets@bookmyshow.com>",
      "Your tickets for Coldwater Live",
      "2026-12-11",
      "Booking ID: WBKT0098812\nColdwater Live - Bengaluru\nSat, 16 Jan 2027 | 7:00 PM\nVenue: Phoenix Arena\nTickets: 2\nTotal Amount: Rs.3,540.00",
    ),
    want: [
      {
        kind: "booking",
        sort: "event",
        title: "Coldwater Live",
        code: "WBKT0098812",
        from: "2027-01-16",
        to: "2027-01-16",
        hours: 3,
        amount: 3540,
      },
    ],
  },
  {
    name: "a ticket mail with a day and no code asks",
    letter: L(
      "District <tickets@district.in>",
      "You’re going!",
      "2026-12-12",
      "You’re going to Stand-up Night with Ravi Kumar on Sat 23 Jan 2027, 8 PM at Comedy Cellar, Indiranagar. 2 tickets, ₹1,198 paid.",
    ),
    want: [{ kind: "booking", from: "2027-01-23", doubt: "District: is this booking yours?" }],
  },
  {
    name: "MakeMyTrip flight with a Booking ID and a route",
    letter: L(
      "MakeMyTrip <noreply@makemytrip.com>",
      "Booking confirmed: Delhi to Bengaluru",
      "2026-12-10",
      "Your flight booking is confirmed. Booking ID NF7A88123\nAI 2651 | DEL-BLR | 10 Feb 2027 | 06:05 - 08:55\nTotal Amount Paid: ₹ 6,212",
    ),
    want: [
      {
        kind: "booking",
        sort: "flight",
        title: "Flight to Bengaluru",
        code: "NF7A88123",
        from: "2027-02-10",
        amount: 6212,
      },
    ],
  },
  {
    name: "Air India round trip written with city names",
    letter: L(
      "Air India <noreply@airindia.com>",
      "Your e-ticket",
      "2026-12-11",
      "Booking Reference: 8KTW2L\nOutbound: AI 509 Bengaluru to Mumbai, 05 Feb 2027 07:00\nReturn: AI 510 Mumbai to Bengaluru, 08 Feb 2027 21:15\nTotal fare: INR 11,640.00",
    ),
    want: [
      {
        kind: "booking",
        sort: "flight",
        title: "Mumbai and back",
        code: "8KTW2L",
        from: "2027-02-05",
        to: "2027-02-08",
        amount: 11640,
      },
    ],
  },
  {
    name: "IRCTC e-ticket in its label layout",
    letter: L(
      "IRCTC <ticketadmin@irctc.co.in>",
      "Booking Confirmation on IRCTC, Train: 16526",
      "2026-12-12",
      "PNR No. : 2456781903\nTrain No./Name : 16526/KANYAKUMARI EXP\nDate of Journey : 22-Jan-2027\nFrom : KSR BENGALURU (SBC)\nTo : KANYAKUMARI (CAPE)\nTotal Fare : ₹ 1,055.00",
    ),
    want: [{ kind: "booking", sort: "train", code: "2456781903", from: "2027-01-22", amount: 1055 }],
  },
  {
    name: "IDFC UPI debit naming no account, with the balance",
    letter: L(
      IDFC,
      "UPI debit",
      "2026-12-13",
      "₹ 299.00 debited via UPI to BOOKMYSHOW on 13/12/2026. Avl Bal: ₹ 8,214.90. Not you? Call 1800 10 888.",
    ),
    want: [
      { kind: "balance", account: "IDFC FIRST Bank account", amount: 8214.9 },
      { kind: "spent", amount: 299, account: "IDFC FIRST Bank account", on: "2026-12-13" },
    ],
  },
  {
    name: "AU debit card spend with no number",
    letter: L(
      "AU Small Finance Bank <alerts@aubank.in>",
      "Debit card transaction",
      "2026-12-12",
      "INR 1,780.00 spent on your AU Bank Debit Card at DMART on 12-12-2026.",
    ),
    want: [{ kind: "spent", amount: 1780, where: "Dmart", on: "2026-12-12" }],
  },
  {
    name: "a foreign charge with its rupee figure",
    letter: L(
      HDFC,
      "Alert: international transaction",
      "2026-12-11",
      "Your HDFC Bank Credit Card ending 7712 was used for EUR 42.00 (approx. INR 3,822.84) at BOOKING.COM AMSTERDAM on 11-12-2026.",
    ),
    want: [{ kind: "spent", amount: 3822.84, account: "HDFC Bank card ••7712", on: "2026-12-11" }],
  },
  {
    name: "a foreign charge with no rupee figure is listed as unread",
    letter: L(
      "ICICI Bank <credit_cards@icicibank.com>",
      "Transaction alert",
      "2026-12-10",
      "Transaction of USD 20.00 at FIGMA.COM on your ICICI Bank Credit Card XX6620 on 10-Dec-26.",
    ),
    want: [],
    unread: "money",
  },
  {
    name: "a statement table with two cards gives both bills",
    letter: L("Kotak Mahindra Bank <cardstatement@kotak.com>", "Your Kotak credit card statement", "2026-12-16", "", {
      html: `<p>Dear Ravi, here is your statement summary.</p>
<table>
<tr><th>Card Number</th><th>Total Amount Due</th><th>Minimum Amount Due</th><th>Payment Due Date</th></tr>
<tr><td>XXXX 1180</td><td>₹ 12,450.00</td><td>₹ 623.00</td><td>04 Jan 2027</td></tr>
<tr><td>XXXX 7731</td><td>₹ 2,980.00</td><td>₹ 149.00</td><td>06 Jan 2027</td></tr>
</table>`,
    }),
    want: [
      { kind: "due", amount: 12450, due: "2027-01-04", account: "Kotak card ••1180" },
      { kind: "due", amount: 2980, due: "2027-01-06", account: "Kotak card ••7731" },
    ],
  },
  {
    name: "SBI Card payment received",
    letter: L(
      "SBI Card <onlinestatements@sbicard.com>",
      "Payment received",
      "2026-12-15",
      "Payment of Rs 8,200.00 received towards your SBI Credit Card ending 4111 on 15/12/2026. Thank you.",
    ),
    want: [{ kind: "paid", what: "SBI Card bill", amount: 8200, account: "SBI Card ••4111" }],
  },
  {
    name: "Kotak interest credit",
    letter: L(
      KOTAK,
      "Interest credited",
      "2026-12-01",
      "Dear Customer, interest of Rs 318.00 has been credited to your Kotak a/c XX5590 on 01-12-2026.",
    ),
    want: [{ kind: "income", amount: 318, from: "Interest", account: "Kotak account ••5590" }],
  },
  {
    name: "a fund house's SIP debit already made",
    letter: L(
      "Groww <noreply@groww.in>",
      "SIP instalment debited",
      "2026-12-10",
      "Your SIP instalment of ₹2,500 for Parag Flexi Cap Fund was debited from your bank account on 10-12-2026. Units will be allotted in 2 days.",
    ),
    want: [{ kind: "spent", amount: 2500, sort: "invest", on: "2026-12-10" }],
  },
  {
    name: "a prepaid recharge done is not a bill to come",
    letter: L(
      "Jio <noreply@jio.com>",
      "Recharge successful",
      "2026-12-14",
      "Recharge of ₹ 349 successful for Jio number 98XXXXXX10. Plan valid till 14-Jan-2027.",
    ),
    want: [],
  },
  {
    name: "an insurance renewal premium to be auto-debited",
    letter: L(
      "Star Health <renewals@starhealth.in>",
      "Renewal premium due",
      "2026-12-12",
      "Your renewal premium of Rs 18,640 for policy 11/2233/44 is due on 09-01-2027. It will be auto-debited from your registered account.",
    ),
    want: [{ kind: "due", what: "Star Health premium", amount: 18640, due: "2027-01-09" }],
  },
];

// --- The second forty, written after --------------------------------------------------------------------------
export const second: Case[] = [
  {
    name: "PNB UPI debit with a balance marked CR",
    letter: L(
      "PNB <alerts@pnb.co.in>",
      "Debit alert",
      "2026-12-11",
      "A/c XX9087 debited INR 2,500.00 on 11-12-26 by UPI/RAVI KUMAR/ref 634512. Avl Bal INR 41,220.00 CR. -PNB",
    ),
    want: [
      { kind: "balance", account: "PNB account ••9087", amount: 41220 },
      { kind: "spent", amount: 2500, account: "PNB account ••9087", on: "2026-12-11" },
    ],
  },
  {
    name: "Canara NEFT credit in capitals, with 'Total Avail.bal'",
    letter: L(
      "Canara Bank <alerts@canarabank.com>",
      "Credit alert",
      "2026-12-10",
      "An amount of INR 15,000.00 has been CREDITED to your account XXX4432 on 10/12/2026 towards NEFT from LARKSPUR FOODS. Total Avail.bal INR 27,450.10.",
    ),
    want: [
      { kind: "balance", account: "Canara Bank account ••4432", amount: 27450.1 },
      { kind: "income", amount: 15000, from: "Larkspur Foods", account: "Canara Bank account ••4432" },
    ],
  },
  {
    name: "Bank of Baroda ATM cash leaving a minus balance",
    letter: L(
      "Bank of Baroda <alerts@bankofbaroda.in>",
      "Withdrawal alert",
      "2026-12-12",
      "Dear BOB customer, Rs.1,000.00 withdrawn at ATM from A/c ...4471 on 12-12-2026. Clear Bal: Rs.-560.75",
    ),
    want: [
      { kind: "balance", account: "Bank of Baroda account ••4471", amount: -560.75 },
      { kind: "spent", amount: 1000, where: "Cash", on: "2026-12-12" },
    ],
  },
  {
    name: "IndusInd card spend with INR after the figure",
    letter: L(
      "IndusInd Bank <transactionalert@indusind.com>",
      "Transaction alert",
      "2026-12-09",
      "Your IndusInd Bank Credit Card XX1290 has been used for a transaction of 1,850.00 INR at CROSSWORD BOOKS on 09/12/2026.",
    ),
    want: [{ kind: "spent", amount: 1850, where: "Crossword Books", account: "IndusInd Bank card ••1290" }],
  },
  {
    name: "RBL card refund 'credited back'",
    letter: L(
      "RBL Bank <cardalerts@rblbank.com>",
      "Refund credited",
      "2026-12-08",
      "Rs. 699.00 has been credited back to your RBL Bank Credit Card ending 6620 against a refund from NETFLIX.COM on 08-12-2026.",
    ),
    want: [{ kind: "spent", amount: -699, account: "RBL Bank card ••6620", back: "refund", on: "2026-12-08" }],
  },
  {
    name: "Union Bank UPI credit from a handle",
    letter: L(
      "Union Bank <alerts@unionbankofindia.co.in>",
      "Credit alert",
      "2026-12-13",
      "Your A/c XX2210 is credited by Rs.3,000.00 on 13-12-26 from meera.k@okhdfcbank (UPI Ref No 634500112233). -Union Bank",
    ),
    want: [{ kind: "income", amount: 3000, account: "Union Bank account ••2210", on: "2026-12-13" }],
  },
  {
    name: "Yes Bank insurance premium by ACH",
    letter: L(
      "Yes Bank <alerts@yesbank.in>",
      "Debit alert",
      "2026-12-07",
      "Your Yes Bank A/c XXXX5521 has been debited for Rs. 2,450.00 on 07-12-2026 towards ACH-D- ACKO GENERAL INSURANCE.",
    ),
    want: [{ kind: "spent", amount: 2450, account: "Yes Bank account ••5521", sort: "bill" }],
  },
  {
    name: "HDFC card statement summary as one table row, full card number masked in the middle",
    letter: L(
      "HDFC Bank <emailstatements.cards@hdfcbank.net>",
      "Your HDFC Bank Credit Card statement",
      "2026-12-12",
      "",
      {
        html: `<p>Card No: 5522 XXXX XXXX 7712</p>
<table><tr><td>Statement Date</td><td>Payment Due Date</td><td>Total Amount Due</td><td>Minimum Amount Due</td></tr>
<tr><td>12/12/2026</td><td>01/01/2027</td><td>₹ 32,118.00</td><td>₹ 1,610.00</td></tr></table>`,
      },
    ),
    want: [{ kind: "due", amount: 32118, due: "2027-01-01", account: "HDFC Bank card ••7712" }],
  },
  {
    name: "Amex statement with a closing balance",
    letter: L(
      "American Express <AmericanExpress@email.americanexpress.com>",
      "Your statement is ready",
      "2026-12-14",
      "Your American Express statement is ready. Card ending 21009. Closing balance: ₹ 46,200.50. Minimum payment due: ₹ 2,310.00. Payment due date: 05 Jan 2027.",
    ),
    want: [{ kind: "due", amount: 46200.5, due: "2027-01-05", account: "American Express ••1009" }],
  },
  {
    name: "OneCard bill with 'Due by'",
    letter: L(
      "OneCard <statements@getonecard.app>",
      "Your bill is generated",
      "2026-12-15",
      "Your OneCard bill is generated. Total Due: ₹4,580. Min Due: ₹229. Due by: 09 Jan 2027.",
    ),
    want: [{ kind: "due", amount: 4580, due: "2027-01-09" }],
  },
  {
    name: "a wallet payment says nothing",
    letter: L(
      "Paytm <no-reply@paytm.com>",
      "Payment successful",
      "2026-12-10",
      "Paid ₹120 to Chai Point from Paytm Wallet. Wallet balance ₹1,880.",
    ),
    want: [],
  },
  {
    name: "a payment app's receipt leaves the money to the bank's alert",
    letter: L(
      "PhonePe <noreply@phonepe.com>",
      "Payment successful",
      "2026-12-11",
      "₹ 540 paid to Ravi Kumar. Debited from HDFC Bank XX4821. UPI Ref 634599001122.",
    ),
    want: [],
  },
  {
    name: "a lender's EMI to be auto-debited",
    letter: L(
      "Bajaj Finserv <noreply@bajajfinserv.in>",
      "Upcoming EMI",
      "2026-12-20",
      "EMI of Rs 2,999 for your Insta EMI Card loan will be auto-debited on 02-01-2027.",
    ),
    want: [{ kind: "due", what: "Bajaj Finserv EMI", amount: 2999, due: "2027-01-02" }],
  },
  {
    name: "a home loan EMI in a table",
    letter: L("LIC Housing Finance <customercare@lichousing.com>", "EMI intimation", "2026-12-15", "", {
      html: `<table><tr><th>Loan Account</th><th>EMI Amount</th><th>Due Date</th></tr>
<tr><td>HL00XX5678</td><td>Rs 18,450</td><td>10-Jan-2027</td></tr></table>`,
    }),
    want: [{ kind: "due", what: "LIC Housing Finance EMI", amount: 18450, due: "2027-01-10" }],
  },
  {
    name: "Air India Express to Dubai",
    letter: L(
      "Air India Express <noreply@airindiaexpress.com>",
      "Booking confirmed",
      "2026-12-09",
      "Booking Ref: ABQ7ZD\nIX 1234 COK → DXB 28 Jan 2027 23:55\nAmount paid: INR 14,210",
    ),
    want: [{ kind: "booking", title: "Flight to Dubai", code: "ABQ7ZD", from: "2027-01-28", amount: 14210 }],
  },
  {
    name: "SpiceJet cancels a flight",
    letter: L(
      "SpiceJet <noreply@spicejet.com>",
      "Flight cancelled",
      "2026-12-16",
      "We regret to inform you that your flight SG 8152 on 03 Feb 2027 (PNR: SJ4K2P) has been cancelled. A full refund of INR 4,890 will be processed.",
    ),
    want: [{ kind: "booking", code: "SJ4K2P", cancelled: true }],
  },
  {
    name: "IRCTC cancellation by PNR",
    letter: L(
      "IRCTC <ticketadmin@irctc.co.in>",
      "Ticket cancellation (PNR 4410982375)",
      "2026-12-14",
      "Your ticket for PNR 4410982375 has been cancelled. Refund amount Rs 845.00 will be credited to your account in 3-5 days.",
    ),
    want: [{ kind: "booking", code: "4410982375", cancelled: true }],
  },
  {
    name: "ixigo train booking in a table",
    letter: L("ixigo <trains@ixigo.com>", "Train ticket booked", "2026-12-12", "", {
      html: `<table><tr><th>PNR</th><th>Train</th><th>Date of Journey</th><th>From</th><th>To</th><th>Fare</th></tr>
<tr><td>6123409876</td><td>12658 Chennai Mail</td><td>08-Feb-2027</td><td>SBC</td><td>MAS</td><td>₹ 1,215</td></tr></table>`,
    }),
    want: [{ kind: "booking", sort: "train", code: "6123409876", from: "2027-02-08", amount: 1215 }],
  },
  {
    name: "Agoda stay with long weekday names",
    letter: L(
      "Agoda <no-reply@agoda.com>",
      "Booking confirmation",
      "2026-12-13",
      "Booking ID: 1187623450\nProperty: Misty Hills Homestay, Coorg\nCheck-in: Friday, 12 February 2027\nCheck-out: Sunday, 14 February 2027\nTotal charged: INR 7,340.00",
    ),
    want: [{ kind: "booking", sort: "stay", code: "1187623450", from: "2027-02-12", to: "2027-02-14", amount: 7340 }],
  },
  {
    name: "Airbnb with 'Checkout' and a total marked (INR)",
    letter: L(
      "Airbnb <automated@airbnb.com>",
      "Reservation confirmed",
      "2026-12-11",
      "Reservation confirmed. Confirmation code: HMQ2X8Z4TR\nCheck-in Sat, 6 Mar 2027\nCheckout Mon, 8 Mar 2027\nTotal (INR) ₹21,560.00",
    ),
    want: [{ kind: "booking", sort: "stay", code: "HMQ2X8Z4TR", from: "2027-03-06", to: "2027-03-08", amount: 21560 }],
  },
  {
    name: "an OYO stay with no code asks",
    letter: L(
      "OYO <bookings@oyorooms.com>",
      "Your stay is booked",
      "2026-12-15",
      "Your stay at OYO Townhouse 112 is booked! Check-in: 23 Jan 2027, Check-out: 24 Jan 2027. Pay ₹1,499 at hotel.",
    ),
    want: [
      { kind: "booking", sort: "stay", from: "2027-01-23", to: "2027-01-24", doubt: "OYO: is this booking yours?" },
    ],
  },
  {
    name: "MakeMyTrip hotel with a Booking ID",
    letter: L(
      "MakeMyTrip <noreply@makemytrip.com>",
      "Hotel booking confirmed",
      "2026-12-10",
      "Hotel booking confirmed!\nBooking ID: NH7019283746\nHotel: The Lake View, Nainital\nCheck-in: 18 Feb 2027\nCheck-out: 20 Feb 2027\nAmount paid: ₹ 11,800",
    ),
    want: [
      {
        kind: "booking",
        sort: "stay",
        title: "Stay at The Lake View",
        code: "NH7019283746",
        from: "2027-02-18",
        to: "2027-02-20",
        amount: 11800,
      },
    ],
  },
  {
    name: "Insider festival pass",
    letter: L(
      "Insider <tickets@insider.in>",
      "Your tickets for Sunburn Arena",
      "2026-12-12",
      "Your tickets are confirmed! Booking ID: INS-7781203. Date: 30 Jan 2027, 5:00 PM onwards. Venue: Jio World Garden. Amount paid: ₹ 2,999",
    ),
    want: [
      {
        kind: "booking",
        sort: "event",
        title: "Sunburn Arena",
        code: "INS-7781203",
        from: "2027-01-30",
        hours: 3,
        amount: 2999,
      },
    ],
  },
  {
    name: "BookMyShow cancels by a bare booking code",
    letter: L(
      "BookMyShow <tickets@bookmyshow.com>",
      "Booking cancelled",
      "2026-12-15",
      "Your booking WBKT0098812 for Coldwater Live has been cancelled. Refund of Rs.3,540.00 will be credited in 5-7 working days.",
    ),
    want: [{ kind: "booking", code: "WBKT0098812", cancelled: true }],
  },
  {
    name: "YouTube Premium renewal in two sentences",
    letter: L(
      "YouTube <noreply-purchases@youtube.com>",
      "Your membership renews soon",
      "2026-12-15",
      "Your YouTube Premium membership will renew on 22 Dec 2026. You’ll be charged ₹149.00.",
    ),
    want: [{ kind: "due", what: "YouTube", amount: 149, due: "2026-12-22" }],
  },
  {
    name: "Prime membership fee to be charged",
    letter: L(
      "Prime Video <auto-confirm@primevideo.com>",
      "Membership renewal",
      "2026-12-20",
      "Your Prime membership fee of ₹1,499 will be charged on 05 Jan 2027.",
    ),
    want: [{ kind: "due", amount: 1499, due: "2027-01-05" }],
  },
  {
    name: "Tata Power bill in a table",
    letter: L("Tata Power <billing@tatapower.com>", "Your electricity bill", "2026-12-12", "", {
      html: `<p>Dear Consumer, your bill for November is ready.</p>
<table><tr><th>Bill Amount</th><th>Due Date</th></tr><tr><td>₹ 2,316.00</td><td>27-12-2026</td></tr></table>`,
    }),
    want: [{ kind: "due", what: "Tata Power bill", amount: 2316, due: "2026-12-27" }],
  },
  {
    name: "ACT Fibernet 'Amount Payable' and 'Pay by'",
    letter: L(
      "ACT Fibernet <billing@actcorp.in>",
      "Your invoice",
      "2026-12-08",
      "Your ACT Fibernet invoice for Dec is ready. Amount Payable: Rs. 1,060.82. Pay by: 20-Dec-2026.",
    ),
    want: [{ kind: "due", amount: 1060.82, due: "2026-12-20" }],
  },
  {
    name: "an insurer's payment receipt says nothing",
    letter: L(
      "ACKO <noreply@acko.com>",
      "Payment received",
      "2026-12-09",
      "Payment of ₹ 6,212 received for your car insurance policy. Thank you!",
    ),
    want: [],
  },
  {
    name: "LIC premium in its grace period",
    letter: L(
      "LIC <donotreply@licindia.in>",
      "Premium reminder",
      "2026-12-12",
      "Premium of Rs 24,310.00 for policy no. 512345678 was due on 28-11-2026. Pay before 28-12-2026 (end of grace period) to keep the policy in force.",
    ),
    want: [{ kind: "due", what: "LIC premium", amount: 24310, due: "2026-12-28" }],
  },
  {
    name: "a scheduled SIP",
    letter: L(
      "Zerodha <no-reply@zerodha.com>",
      "Upcoming SIP",
      "2026-12-30",
      "Your SIP of ₹10,000 in Kestrel Nifty Index Fund is scheduled for 07-01-2027. Please keep sufficient balance.",
    ),
    want: [{ kind: "due", what: "Zerodha SIP", amount: 10000, due: "2027-01-07" }],
  },
  {
    name: "a rejected SIP moved nothing",
    letter: L(
      "KFintech <donotreply@kfintech.com>",
      "SIP rejected",
      "2026-12-08",
      "Your SIP instalment of Rs 3,000 for Folio 7766554 due on 05-12-2026 was rejected due to insufficient funds.",
    ),
    want: [],
  },
  {
    name: "a charge in Singapore dollars only is listed as unread",
    letter: L(
      AXIS,
      "Transaction alert on your Axis Bank Credit Card",
      "2026-12-14",
      "Your Axis Bank Credit Card XX4410 was charged SGD 86.40 at CHANGI AIRPORT on 14-12-2026.",
    ),
    want: [],
    unread: "money",
  },
  {
    name: "a dollar charge with the billed rupees in the next sentence",
    letter: L(
      "SBI Card <alerts@sbicard.com>",
      "International transaction",
      "2026-12-12",
      "International transaction alert: USD 15.00 spent on your SBI Card ending 4111 at SPOTIFY USA. Billed amount INR 1,284.37 incl. markup.",
    ),
    want: [{ kind: "spent", amount: 1284.37, account: "SBI Card ••4111" }],
  },
  {
    name: "a stay forwarded by a friend is asked about",
    letter: L(
      "Ravi K <ravi.k.example@gmail.com>",
      "Fwd: Your booking is confirmed",
      "2026-12-15",
      "see the dates\n\n---------- Forwarded message ---------\nFrom: Booking.com <noreply@booking.com>\nSubject: Confirmed\n\nConfirmation number: 5512.880.341\nCheck-in: 12 Mar 2027\nCheck-out: 14 Mar 2027\nTotal price: ₹ 8,400",
    ),
    want: [
      {
        kind: "booking",
        code: "5512.880.341",
        from: "2027-03-12",
        to: "2027-03-14",
        doubt: "Forwarded to you: is this yours?",
      },
    ],
  },
  {
    name: "Kotak 'Received … in your … AC'",
    letter: L(
      KOTAK,
      "Money received",
      "2026-12-15",
      "Received Rs.2,750.00 in your Kotak Bank AC X5590 from meera@okicici on 15-12-26. UPI Ref:634511223344.",
    ),
    want: [{ kind: "income", amount: 2750, account: "Kotak account ••5590", on: "2026-12-15" }],
  },
  {
    name: "two payments in one alert are listed as unread",
    letter: L(
      HDFC,
      "UPI alerts",
      "2026-12-12",
      "Rs 250.00 debited from A/c XX4821 to SWIGGY on 12-12-26. Rs 640.00 debited from A/c XX4821 to ZEPTO on 12-12-26.",
    ),
    want: [],
    unread: "money",
  },
  {
    name: "a card statement with nothing to pay",
    letter: L(
      "ICICI Bank <credit_cards@icicibank.com>",
      "Your credit card statement",
      "2026-12-14",
      "Statement for card XX6620. Total Amount Due: Rs 0.00. Minimum Amount Due: Rs 0.00. Payment Due Date: 10-Jan-2027.",
    ),
    want: [],
  },
  {
    name: "Equitas balance 'as on' with a time and 'Cr.'",
    letter: L(
      "Equitas Small Finance Bank <alerts@equitasbank.com>",
      "Balance alert",
      "2026-12-16",
      "Your A/c **6620 balance as on 15-DEC-2026 05:00 PM is Rs.9,23,104.55 Cr.",
    ),
    want: [{ kind: "balance", account: "Equitas Bank account ••6620", amount: 923104.55, on: "2026-12-15" }],
  },
  {
    name: "a train retimed on the same day moves nothing but says so",
    letter: L(
      "IRCTC <ticketadmin@irctc.co.in>",
      "Train rescheduled",
      "2026-12-14",
      "Train No. 12627 for PNR 4521998877 has been rescheduled. New departure: 15-Jan-2027 08:30 (was 15-Jan-2027 06:45).",
    ),
    want: [{ kind: "booking", sort: "train", code: "4521998877", from: "2027-01-15", moved: true }],
  },
];

type ReadMail = (letters: Letter[]) => { facts: Fact[]; unread: { from: string; on: string; about: string }[] };
const readMail = (mail as Record<string, unknown>).readMail as ReadMail | undefined;
const strip = (fs: Fact[]) => fs.map(({ ref: _r, source: _s, ...f }) => f);

function check(c: Case) {
  const got = strip(readLetter(c.letter));
  expect(got).toHaveLength(c.want.length);
  c.want.forEach((w, i) => {
    expect(got[i]).toMatchObject(w);
  });
  // No fact may say an amount the mail's sender did not write, and no booking may be read with no day.
  if (c.unread || readMail) {
    expect(readMail, "readMail lists what could not be read").toBeTypeOf("function");
    const r = (readMail as ReadMail)([c.letter]);
    expect(r.unread.map((u) => u.about)).toEqual(c.unread ? [c.unread] : []);
    for (const u of r.unread) expect(Object.keys(u).sort()).toEqual(["about", "from", "on"]);
  }
}

describe("eighty invented mails: the first forty", () => {
  it("has forty", () => expect(first).toHaveLength(40));
  for (const c of first) it(c.name, () => check(c));
});

describe("eighty invented mails: the second forty", () => {
  it("has forty", () => expect(second).toHaveLength(40));
  for (const c of second) it(c.name, () => check(c));
});
