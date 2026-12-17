// Invented letters in invented formats modelled on how Indian banks, card issuers, airlines, rail and hotels
// write. Every person, account, amount and code here is made up. The bar: no wrong fact on any of them.
import { describe, expect, it } from "vitest";
import { type Fact, type Letter, readLetter } from "../src/index.ts";

let n = 0;
const L = (from: string, subject: string, on: string, text: string, extra: Partial<Letter> = {}): Letter => ({
  id: `m${++n}`,
  from,
  subject,
  on,
  text,
  ...extra,
});
const HDFC = "HDFC Bank InstaAlerts <alerts@hdfcbank.net>";
const ICICI = "ICICI Bank <credit_cards@icicibank.com>";

/** Facts without the bookkeeping fields, so a case reads as what it says. */
const read = (l: Letter) => readLetter(l).map(({ ref: _r, source: _s, ...f }) => f);

interface Case {
  name: string;
  letter: Letter;
  want: Partial<Fact>[];
}

const cases: Case[] = [
  {
    name: "UPI debit, plain text",
    letter: L(
      HDFC,
      "❗ You have done a UPI txn. Check details!",
      "2026-12-08",
      `Dear Customer,

Rs.450.00 has been debited from account 4821 to VPA ravi.s@okicici RAVI S on 08-12-26.

Your UPI transaction reference number is 634512987654.

If you did not authorize this transaction, please report it immediately by calling 18002586161 Or SMS BLOCK UPI to 7308080808.

Warm Regards,
HDFC Bank`,
    ),
    want: [{ kind: "spent", amount: 450, where: "Ravi S", account: "HDFC Bank account ••4821", on: "2026-12-08" }],
  },
  {
    name: "credit card charge in HTML, with a hidden preheader offering cashback",
    letter: L(HDFC, "Alert : Update on your HDFC Bank Credit Card", "2026-12-09", "", {
      html: `<html><head><title>Alert</title><style>.x{color:red}</style></head><body>
<div style="display:none;max-height:0;overflow:hidden">Win up to Rs 50,000 cashback this festive season!</div>
<table><tr><td><p>Dear Card Member,</p>
<p>Thank you for using your HDFC Bank Credit Card ending 7712 for Rs 1,249.00 at SWIGGY on 09-12-2026 19:42:10.</p>
<p>Authorization code:- 004512</p></td></tr></table>
<p style="font-size:11px">Never share your card number, CVV or OTP with anyone. Call 1800 202 6161 if not done by you.</p>
</body></html>`,
    }),
    want: [{ kind: "spent", amount: 1249, where: "Swiggy", account: "HDFC Bank card ••7712", on: "2026-12-09" }],
  },
  {
    name: "card charge told only by labels in a table",
    letter: L(
      "Axis Bank Alerts <alerts@axisbank.com>",
      "Transaction alert on your Axis Bank Credit Card",
      "2026-12-10",
      "",
      {
        html: `<table>
<tr><td>Axis Bank Credit Card No.</td><td>XX4410</td></tr>
<tr><td>Transaction Amount:</td><td>INR 890.00</td></tr>
<tr><td>Merchant Name:</td><td>ZEPTO MARKETPLACE</td></tr>
<tr><td>Date &amp; Time:</td><td>10-12-2026, 08:15:32 IST</td></tr>
<tr><td>Available Limit*:</td><td>INR 1,48,220.00</td></tr></table>`,
      },
    ),
    want: [
      { kind: "spent", amount: 890, where: "Zepto Marketplace", account: "Axis Bank card ••4410", on: "2026-12-10" },
    ],
  },
  {
    name: "account debit with the available balance after it",
    letter: L(
      "ICICI Bank <alerts@icicibank.com>",
      "Transaction alert for your ICICI Bank account",
      "2026-12-05",
      "Dear Customer, your ICICI Bank Account XX3390 has been debited with INR 2,150.00 on 05-Dec-26. Info: BIL*BESCOM ELECTRICITY. The Available Balance is INR 38,412.55.",
    ),
    want: [
      { kind: "balance", account: "ICICI Bank account ••3390", amount: 38412.55, on: "2026-12-05" },
      {
        kind: "spent",
        amount: 2150,
        sort: "bill",
        where: "Bescom Electricity",
        account: "ICICI Bank account ••3390",
        on: "2026-12-05",
      },
    ],
  },
  {
    name: "salary credit by NEFT",
    letter: L(
      "SBI <donotreply.sbiatm@alerts.sbi.co.in>",
      "Credit alert",
      "2026-11-30",
      "Dear Customer, Your A/C XXXXX6612 has a credit by NEFT of Rs 84,500.00 on 30/11/26 from NORTHWIND TECH PVT LTD SALARY NOV. Avl Bal Rs 1,02,330.00 -SBI",
    ),
    want: [
      { kind: "balance", account: "SBI account ••6612", amount: 102330, on: "2026-11-30" },
      {
        kind: "income",
        amount: 84500,
        from: "Northwind Tech",
        salary: true,
        account: "SBI account ••6612",
        on: "2026-11-30",
      },
    ],
  },
  {
    name: "a balance notice with no payment, dated the day before",
    letter: L(
      "Kotak <bankalerts@kotak.com>",
      "Balance update",
      "2026-12-08",
      "Dear Customer, the available balance in your Kotak account xx2047 is Rs. 56,780.25 as of 07-Dec-2026.",
    ),
    want: [{ kind: "balance", account: "Kotak account ••2047", amount: 56780.25, on: "2026-12-07" }],
  },
  {
    name: "card bill as a header row over a value row",
    letter: L(HDFC, "Your HDFC Bank Credit Card statement for December 2026", "2026-12-12", "", {
      html: `<p>Dear Card Member, your Credit Card statement for card ending 7712 is ready.</p>
<table><tr><th>Total Amount Due</th><th>Minimum Amount Due</th><th>Payment Due Date</th></tr>
<tr><td>Rs. 24,560.00</td><td>Rs. 1,230.00</td><td>05/01/2027</td></tr></table>`,
    }),
    want: [
      {
        kind: "due",
        what: "HDFC Bank card ••7712 bill",
        amount: 24560,
        due: "2027-01-05",
        account: "HDFC Bank card ••7712",
      },
    ],
  },
  {
    name: "card bill with the minimum written first",
    letter: L(
      "SBI Card <statements@sbicard.com>",
      "Your SBI Card e-statement",
      "2026-12-11",
      `Dear Cardholder,
Your statement for SBI Card ending 9921 has been generated.
Minimum Amount Due: Rs 2,100.00
Total Amount Due: Rs 41,980.50
Payment Due Date: 02-Jan-2027`,
    ),
    want: [{ kind: "due", what: "SBI Card ••9921 bill", amount: 41980.5, due: "2027-01-02" }],
  },
  {
    name: "a reminder naming only the minimum due says nothing",
    letter: L(
      "SBI Card <alerts@sbicard.com>",
      "Payment reminder",
      "2026-12-20",
      "Reminder: Minimum amount due of Rs 1,500 on your SBI Card ending 9921 is payable by 28 Dec 2026.",
    ),
    want: [],
  },
  {
    name: "card payment received is a bill paid, not income",
    letter: L(
      "SBI Card <alerts@sbicard.com>",
      "Payment received",
      "2026-12-21",
      "We have received payment of Rs 41,980.50 towards your SBI Card ending 9921 on 20-Dec-2026. Thank you.",
    ),
    want: [{ kind: "paid", amount: 41980.5, account: "SBI Card ••9921", on: "2026-12-20" }],
  },
  {
    name: "a card charge",
    letter: L(
      ICICI,
      "Transaction alert",
      "2026-12-01",
      "INR 2,499.00 spent on ICICI Bank Card XX5521 on 01-Dec-26 at MYNTRA. Avl Lmt: INR 1,12,500.00. To dispute, call 18001080.",
    ),
    want: [{ kind: "spent", amount: 2499, where: "Myntra", account: "ICICI Bank card ••5521", on: "2026-12-01" }],
  },
  {
    name: "the same charge reversed gives the money back",
    letter: L(
      ICICI,
      "Transaction reversal",
      "2026-12-03",
      "Dear Customer, the transaction of INR 2,499.00 on your ICICI Bank Credit Card XX5521 at MYNTRA on 02-Dec-26 has been reversed. The amount will reflect in your card account.",
    ),
    // Money back is dated the day it came back, never the day of the charge it undoes.
    want: [{ kind: "spent", amount: -2499, where: "Myntra", account: "ICICI Bank card ••5521", on: "2026-12-03" }],
  },
  {
    name: "an OTP mail with an amount is not a payment",
    letter: L(
      HDFC,
      "OTP for your transaction",
      "2026-12-09",
      "OTP is 482913 for txn of INR 5,000.00 at CROMA on HDFC Bank card ending 7712. Valid till 10:42. Do not share OTP for security reasons.",
    ),
    want: [],
  },
  {
    name: "marketing with 'up to Rs 50,000' from the alerts address",
    letter: L(
      HDFC,
      "You're pre-approved!",
      "2026-12-09",
      "Pre-approved personal loan of up to Rs 5,00,000 credited instantly to your account XX4821! Apply now. Get cashback up to Rs 50,000 on your Credit Card.",
    ),
    want: [],
  },
  {
    name: "marketing from a bank's mailer sub-domain",
    letter: L(
      "HDFC Bank <offers@mailers.hdfcbank.net>",
      "Rs 2,000 off on flights",
      "2026-12-09",
      "Book flights and get Rs 2,000 off. Use your HDFC Bank Credit Card ending 7712. Spent Rs 5,000? Get more.",
    ),
    want: [],
  },
  {
    name: "a wallet balance is not the bank balance",
    letter: L(
      "Paytm <no-reply@paytm.com>",
      "Money added",
      "2026-12-09",
      "Rs 1,250 added to your Paytm Wallet from your bank account XX4821. Updated wallet balance: Rs 1,890.",
    ),
    want: [],
  },
  {
    name: "a FASTag toll and its tag balance are neither spending nor a bank balance",
    letter: L(
      "ICICI Bank <fastag@icicibank.com>",
      "FASTag toll deduction",
      "2026-12-09",
      "Toll transaction of Rs 85.00 at KARJAN TOLL PLAZA for vehicle MH12AB3456 debited from your ICICI Bank FASTag account XX9012. Available balance: Rs 340.50.",
    ),
    want: [],
  },
  {
    name: "a forwarded bank alert is somebody's older news",
    letter: L(
      "Meera <meera.k@example.com>",
      "Fwd: Rs.3,200.00 debited",
      "2026-12-09",
      `fyi

---------- Forwarded message ---------
From: HDFC Bank InstaAlerts <alerts@hdfcbank.net>
Date: Mon, 7 Dec 2026 at 10:02
Subject: You have done a UPI txn
To: <ravi@example.com>

Dear Customer, Rs.3,200.00 has been debited from account 1188 to VPA shop@ybl on 07-12-26.`,
    ),
    want: [],
  },
  {
    name: "a forwarded flight booking becomes a question",
    letter: L(
      "Ravi <ravi@example.com>",
      "Fwd: Your IndiGo itinerary - PNR P3QR7T",
      "2026-12-10",
      `---------- Forwarded message ---------
From: IndiGo <reservations@customer.goindigo.in>
Subject: Your IndiGo itinerary
To: <ravi@example.com>

Booking confirmed
PNR: P3QR7T
6E 512 | BOM → GOI | Sat, 16 Jan 2027 | 09:10 - 10:25`,
    ),
    want: [
      {
        kind: "booking",
        title: "Flight to Goa",
        from: "2027-01-16",
        to: "2027-01-16",
        code: "P3QR7T",
        doubt: "Forwarded to you: is this yours?",
      },
    ],
  },
  {
    name: "a round trip, as text",
    letter: L(
      "IndiGo <reservations@customer.goindigo.in>",
      "Your IndiGo itinerary - PNR K7QX2M",
      "2026-12-10",
      `Booking confirmed
PNR: K7QX2M
6E 2134 | BLR → GOI | Fri, 15 Jan 2027 | 06:10 - 07:25
6E 2137 | GOI → BLR | Sun, 17 Jan 2027 | 21:30 - 22:40
Total amount paid: Rs 9,720`,
    ),
    want: [
      {
        kind: "booking",
        sort: "flight",
        title: "Goa and back",
        from: "2027-01-15",
        to: "2027-01-17",
        code: "K7QX2M",
        amount: 9720,
      },
    ],
  },
  {
    name: "a cancelled flight",
    letter: L(
      "IndiGo <reservations@customer.goindigo.in>",
      "Your booking PNR K7QX2M has been cancelled",
      "2026-12-14",
      "Dear Meera, your booking with PNR K7QX2M for flight 6E 2134 BLR → GOI on 15 Jan 2027 has been cancelled. Refund of Rs 4,860 will be processed in 7 days.",
    ),
    want: [{ kind: "booking", cancelled: true, code: "K7QX2M", from: "2027-01-15" }],
  },
  {
    name: "a round trip in JSON-LD, two passengers",
    letter: L("Air India <noreply@airindia.com>", "Your e-ticket", "2026-12-10", "", {
      html: `<html><head><script type="application/ld+json">[
 {"@context":"http://schema.org","@type":"FlightReservation","reservationNumber":"AB12CD","reservationStatus":"http://schema.org/ReservationConfirmed",
  "underName":{"@type":"Person","name":"Meera K"},"totalPrice":"12450","priceCurrency":"INR",
  "reservationFor":{"@type":"Flight","flightNumber":"803","airline":{"@type":"Airline","iataCode":"AI"},
   "departureAirport":{"@type":"Airport","iataCode":"BLR"},"departureTime":"2027-02-05T06:00:00+05:30",
   "arrivalAirport":{"@type":"Airport","iataCode":"DEL"},"arrivalTime":"2027-02-05T08:50:00+05:30"}},
 {"@context":"http://schema.org","@type":"FlightReservation","reservationNumber":"AB12CD",
  "underName":{"@type":"Person","name":"Ravi K"},
  "reservationFor":{"@type":"Flight","flightNumber":"803",
   "departureAirport":{"@type":"Airport","iataCode":"BLR"},"departureTime":"2027-02-05T06:00:00+05:30",
   "arrivalAirport":{"@type":"Airport","iataCode":"DEL"},"arrivalTime":"2027-02-05T08:50:00+05:30"}},
 {"@context":"http://schema.org","@type":"FlightReservation","reservationNumber":"AB12CD",
  "reservationFor":{"@type":"Flight","flightNumber":"504",
   "departureAirport":{"@type":"Airport","iataCode":"DEL"},"departureTime":"2027-02-08T19:00:00+05:30",
   "arrivalAirport":{"@type":"Airport","iataCode":"BLR"},"arrivalTime":"2027-02-08T21:45:00+05:30"}}
]</script></head><body><p>Have a good trip. Total Rs 12,450.</p></body></html>`,
    }),
    want: [
      {
        kind: "booking",
        sort: "flight",
        title: "Delhi and back",
        from: "2027-02-05",
        to: "2027-02-08",
        code: "AB12CD",
        amount: 12450,
      },
    ],
  },
  {
    name: "a hotel stay in microdata",
    letter: L("Booking.com <noreply@booking.com>", "Your booking is confirmed", "2026-12-10", "", {
      html: `<div itemscope itemtype="http://schema.org/LodgingReservation">
<meta itemprop="reservationNumber" content="3311729"/>
<link itemprop="reservationStatus" href="http://schema.org/ReservationConfirmed"/>
<div itemprop="reservationFor" itemscope itemtype="http://schema.org/LodgingBusiness">
 <span itemprop="name">Sea Breeze Cottages</span>
 <div itemprop="address" itemscope itemtype="http://schema.org/PostalAddress"><span itemprop="addressLocality">Goa</span></div>
</div>
<meta itemprop="checkinDate" content="2027-01-15T14:00:00+05:30"/>
<meta itemprop="checkoutDate" content="2027-01-17T11:00:00+05:30"/>
<meta itemprop="totalPrice" content="7800"/><meta itemprop="priceCurrency" content="INR"/>
</div><p>Check-in from 14:00. Free cancellation until 10 Jan 2027.</p>`,
    }),
    want: [
      {
        kind: "booking",
        sort: "stay",
        title: "Stay at Sea Breeze Cottages",
        from: "2027-01-15",
        to: "2027-01-17",
        code: "3311729",
        amount: 7800,
      },
    ],
  },
  {
    name: "a homestay as text, with free cancellation that is not a cancellation",
    letter: L(
      "Agoda <no-reply@agoda.com>",
      "Booking confirmed: Hilltop Homestay, Coorg",
      "2026-12-12",
      `Booking ID: 845512093
Property: Hilltop Homestay
Check-in: Sat, 6 Feb 2027 (from 12:00)
Check-out: Mon, 8 Feb 2027 (until 11:00)
Total price: Rs 6,400
Free cancellation until 1 Feb 2027.`,
    ),
    want: [
      {
        kind: "booking",
        sort: "stay",
        title: "Stay at Hilltop Homestay",
        from: "2027-02-06",
        to: "2027-02-08",
        code: "845512093",
        amount: 6400,
      },
    ],
  },
  {
    name: "a train ticket",
    letter: L(
      "IRCTC <ticketadmin@irctc.co.in>",
      "Booking Confirmation on IRCTC, Train: 12627, 22-Jan-2027, SL, SBC - MAO",
      "2026-12-12",
      `PNR No.: 4521367890
Train No./Name: 12627/KARNATAKA EXP
Date of Journey: 22-Jan-2027
From: KSR BENGALURU (SBC)
To: MADGAON (MAO)
Total Fare: Rs 1,140.00`,
    ),
    want: [
      {
        kind: "booking",
        sort: "train",
        title: "Train to Madgaon",
        from: "2027-01-22",
        to: "2027-01-22",
        code: "4521367890",
        amount: 1140,
      },
    ],
  },
  {
    name: "a bus ticket",
    letter: L(
      "redBus <tickets@redbus.in>",
      "Your redBus ticket: Bengaluru to Mysuru",
      "2026-12-12",
      `Ticket No: TN8K22Q1
Journey Date: 30 Jan 2027
Bengaluru to Mysuru
Departure: 07:00
Total Fare: Rs 450`,
    ),
    want: [{ kind: "booking", sort: "bus", title: "Bus to Mysuru", from: "2027-01-30", code: "TN8K22Q1", amount: 450 }],
  },
  {
    name: "a concert in JSON-LD takes its evening, not the day",
    letter: L("BookMyShow <tickets@bookmyshow.com>", "Your tickets", "2026-12-12", "", {
      html: `<script type="application/ld+json">{"@context":"http://schema.org","@type":"EventReservation","reservationNumber":"BMS7781",
"reservationFor":{"@type":"Event","name":"Indie Night Live","startDate":"2027-02-13T19:00:00+05:30","endDate":"2027-02-13T22:30:00+05:30",
"location":{"@type":"Place","name":"Riverside Arena"}},"totalPrice":"1200","priceCurrency":"INR"}</script>`,
    }),
    want: [
      {
        kind: "booking",
        sort: "event",
        title: "Indie Night Live",
        from: "2027-02-13",
        to: "2027-02-13",
        hours: 3.5,
        amount: 1200,
        code: "BMS7781",
      },
    ],
  },
  {
    name: "a subscription renewal across two sentences",
    letter: L(
      "Netflix <info@account.netflix.com>",
      "Your membership renews soon",
      "2026-12-15",
      "Your membership will renew on 20 January 2027. You’ll be charged ₹649 using your saved card.",
    ),
    want: [{ kind: "due", what: "Netflix", amount: 649, due: "2027-01-20" }],
  },
  {
    name: "an EMI reminder, ignoring the late fee",
    letter: L(
      "Bajaj Finserv <noreply@bajajfinserv.in>",
      "EMI reminder",
      "2026-12-20",
      "Dear Customer, your EMI of Rs 6,870 for loan account XXXX3021 is due on 05-01-2027. Please keep sufficient balance in your bank account. A late payment fee of Rs 500 may apply.",
    ),
    want: [{ kind: "due", what: "Bajaj Finserv EMI", amount: 6870, due: "2027-01-05" }],
  },
  {
    name: "a SIP that will be debited",
    letter: L(
      "Groww <noreply@groww.in>",
      "Upcoming SIP",
      "2026-12-28",
      "Your SIP of ₹5,000 in Northwind Flexi Cap Fund will be debited on 10 Jan 2027.",
    ),
    want: [{ kind: "due", what: "Groww SIP", amount: 5000, due: "2027-01-10" }],
  },
  {
    name: "an insurance premium",
    letter: L(
      "Star Health <renewals@starhealth.in>",
      "Policy renewal",
      "2026-12-18",
      "Premium of Rs 18,450 for policy no. P/7731/2026 is due on 15/01/2027. Renew now to stay covered.",
    ),
    want: [{ kind: "due", what: "Star Health premium", amount: 18450, due: "2027-01-15" }],
  },
  {
    name: "an electricity bill",
    letter: L(
      "BESCOM <ebill@bescom.co.in>",
      "Electricity bill",
      "2026-12-14",
      "Your electricity bill of Rs 1,186.00 for account 77120045 is due on 28-12-2026.",
    ),
    want: [{ kind: "due", what: "BESCOM bill", amount: 1186, due: "2026-12-28" }],
  },
  {
    name: "a foreign-currency charge has no rupee figure",
    letter: L(
      HDFC,
      "Alert",
      "2026-12-06",
      "USD 12.99 spent on your HDFC Bank Credit Card ending 7712 at CLOUDHOST INC on 06-12-2026.",
    ),
    want: [],
  },
  {
    name: "a declined payment",
    letter: L(
      HDFC,
      "Transaction declined",
      "2026-12-06",
      "Your transaction of Rs 1,999.00 on HDFC Bank card ending 7712 at FLIPKART has been declined due to incorrect PIN.",
    ),
    want: [],
  },
  {
    name: "paying the card bill from the bank is a bill paid",
    letter: L(
      HDFC,
      "Debit alert",
      "2026-12-28",
      "Rs.24,560.00 has been debited from account 4821 towards HDFC Bank Credit Card payment on 28-12-26.",
    ),
    want: [{ kind: "paid", what: "Card bill", amount: 24560, account: "HDFC Bank account ••4821", on: "2026-12-28" }],
  },
  {
    name: "a look-alike sender, signed by someone else",
    letter: L(
      HDFC,
      "Debit alert",
      "2026-12-09",
      "Rs.9,999.00 has been debited from account 4821 to VPA prize@ybl on 09-12-26. Avl Bal Rs 2,00,000.00",
      { signedBy: "bulk-sender.example" },
    ),
    want: [],
  },
  {
    name: "two different payments in one mail is unclear",
    letter: L(
      HDFC,
      "Account update",
      "2026-12-09",
      "Rs 500.00 debited from a/c XX4821 on 08-12-26. Rs 1,200.00 credited to a/c XX4821 on 09-12-26.",
    ),
    want: [],
  },
  {
    name: "money moved to the person's own account",
    letter: L(
      HDFC,
      "Debit alert",
      "2026-12-09",
      "Rs 20,000.00 debited from A/c XX4821 on 09-12-26 to own account XX9910 by IMPS.",
    ),
    want: [{ kind: "spent", amount: 20000, sort: "self", account: "HDFC Bank account ••4821" }],
  },
  {
    name: "a refund into the account",
    letter: L(
      HDFC,
      "Credit alert",
      "2026-12-09",
      "Rs 349.00 credited to your a/c XX4821 on 09-12-26 as refund from SWIGGY.",
    ),
    want: [{ kind: "spent", amount: -349, where: "Swiggy", account: "HDFC Bank account ••4821" }],
  },
  {
    name: "a debit card charge names no balance it can't vouch for",
    letter: L(
      HDFC,
      "Debit card alert",
      "2026-12-09",
      "Rs 640.00 spent on your HDFC Bank Debit Card ending 3307 at CAFE AROMA on 09-12-2026. Avl Bal: Rs 22,410.00",
    ),
    want: [{ kind: "spent", amount: 640, where: "Cafe Aroma", account: "HDFC Bank debit card ••3307" }],
  },
  {
    name: "a newsletter from a stranger says nothing",
    letter: L(
      "Deals Daily <hello@deals.example>",
      "Big savings",
      "2026-12-09",
      "Your bill of Rs 999 is due on 20 Dec 2026! Save up to Rs 5,000 today.",
    ),
    want: [],
  },
];

describe("readLetter", () => {
  it("has at least 30 invented letters", () => {
    expect(cases.length).toBeGreaterThanOrEqual(30);
  });
  for (const c of cases) {
    it(c.name, () => {
      const got = read(c.letter);
      expect(got).toHaveLength(c.want.length);
      c.want.forEach((w, i) => {
        expect(got[i]).toMatchObject(w as Record<string, unknown>);
      });
    });
  }

  it("never reads the same letter differently twice", () => {
    for (const c of cases) expect(readLetter(c.letter)).toEqual(readLetter(c.letter));
  });

  it("gives each fact a ref from its own mail", () => {
    const l = cases[3]?.letter as Letter;
    for (const f of readLetter(l)) expect(f.ref.startsWith(`${l.id}#`)).toBe(true);
  });
});

describe("readLetter, more traps", () => {
  const more: Case[] = [
    {
      name: "a SIP the bank will debit is a due, not a payment",
      letter: L(
        HDFC,
        "Upcoming debit",
        "2026-12-28",
        "Dear Customer, your SIP of Rs 5,000.00 will be debited from a/c XX4821 on 10-Jan-2027 towards Northwind Flexi Cap Fund.",
      ),
      want: [{ kind: "due", what: "HDFC Bank SIP", amount: 5000, due: "2027-01-10" }],
    },
    {
      name: "an airline sale that lists a flight is not a booking",
      letter: L(
        "IndiGo <hello@customer.goindigo.in>",
        "Fares from Rs 2,499",
        "2026-12-10",
        "Fly 6E 2134 BLR → GOI on 15 Jan 2027 from just Rs 2,499. Book now!",
      ),
      want: [],
    },
    {
      name: "a debit dated like 12Dec26",
      letter: L(
        "SBI <donotreply.sbiatm@alerts.sbi.co.in>",
        "Debit alert",
        "2026-12-13",
        "Dear Customer, Your a/c no. XXXXXXXX1234 is debited for Rs.500.00 on 12Dec26 and a/c XXXXXX5678 credited (IMPS Ref no 634512).",
      ),
      want: [{ kind: "spent", amount: 500, account: "SBI account ••1234", on: "2026-12-12" }],
    },
    {
      name: "a card bill on one line, with a zero-rupee reward line",
      letter: L(
        "Axis Bank <cc.statements@axisbank.com>",
        "Your Axis Bank Credit Card statement",
        "2026-12-16",
        "Your statement is ready for card ending 4410. Total Due: Rs. 5,230.00 Min Due: Rs. 262.00 Due Date: 15-JAN-27. Cashback earned: Rs 0.00",
      ),
      want: [{ kind: "due", what: "Axis Bank card ••4410 bill", amount: 5230, due: "2027-01-15" }],
    },
    {
      name: "a card bill in credit asks for nothing",
      letter: L(
        "Axis Bank <cc.statements@axisbank.com>",
        "Your Axis Bank Credit Card statement",
        "2026-12-16",
        "Statement for card ending 4410. Total Amount Due: Rs. 1,200.00 Cr. Minimum Amount Due: Rs. 0.00. Payment Due Date: 15-Jan-2027.",
      ),
      want: [],
    },
    {
      name: "web check-in for a booked flight repeats the booking, by its code",
      letter: L(
        "IndiGo <reservations@customer.goindigo.in>",
        "Web check-in is open",
        "2027-01-13",
        "Web check-in is now open for PNR K7QX2M. 6E 2134 | BLR → GOI | 15 Jan 2027 | 06:10",
      ),
      want: [{ kind: "booking", code: "K7QX2M", from: "2027-01-15", title: "Flight to Goa" }],
    },
    {
      name: "a booking in markup from an unknown sender becomes a question",
      letter: L("Lakeview Stays <stay@lakeview-stays.example>", "Your stay", "2026-12-10", "", {
        html: `<script type="application/ld+json">{"@type":"LodgingReservation","reservationNumber":"LV-77",
"reservationFor":{"@type":"LodgingBusiness","name":"Lakeview Stays"},"checkinDate":"2027-03-05","checkoutDate":"2027-03-07"}</script>`,
      }),
      want: [
        {
          kind: "booking",
          title: "Stay at Lakeview Stays",
          from: "2027-03-05",
          to: "2027-03-07",
          doubt: "I don’t know lakeview-stays.example: is this yours?",
        },
      ],
    },
    {
      name: "a shop's markup booking is asked about too",
      letter: L("Amazon <order-update@amazon.in>", "Your order", "2026-12-10", "", {
        html: `<script type="application/ld+json">{"@type":"EventReservation","reservationNumber":"Q9",
"reservationFor":{"@type":"Event","name":"Pottery Workshop","startDate":"2027-01-09"}}</script>`,
      }),
      want: [{ kind: "booking", title: "Pottery Workshop", doubt: "Amazon doesn’t usually send this: is it yours?" }],
    },
  ];
  for (const c of more) {
    it(c.name, () => {
      const got = read(c.letter);
      expect(got).toHaveLength(c.want.length);
      c.want.forEach((w, i) => {
        expect(got[i]).toMatchObject(w as Record<string, unknown>);
      });
    });
  }
});
