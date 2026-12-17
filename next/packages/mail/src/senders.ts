// Who wrote a mail decides what it may tell us. Only a bank may state a balance; only a card issuer a card bill.
// The list says what is worth reading, by the domain that signed the mail. Public brand domains only.
import { domainOf } from "./text.ts";

export type Kind =
  "bank" | "card" | "wallet" | "travel" | "events" | "merchant" | "bills" | "invest" | "lender" | "insurance";

export interface Sender {
  name: string;
  kind: Kind | null;
  domain: string;
  /** A marketing sub-domain ("offers.", "mailers.") of an otherwise known sender. */
  promo: boolean;
}

const T: [Kind, Record<string, string>][] = [
  [
    "bank",
    {
      "hdfcbank.net": "HDFC Bank",
      "hdfcbank.com": "HDFC Bank",
      "hdfcbank.bank.in": "HDFC Bank",
      "hdfc.bank.in": "HDFC Bank",
      "icicibank.com": "ICICI Bank",
      "icici.bank.in": "ICICI Bank",
      "axisbank.com": "Axis Bank",
      "axis.bank.in": "Axis Bank",
      "sbi.co.in": "SBI",
      "sbi.bank.in": "SBI",
      "kotak.com": "Kotak",
      "kotak.bank.in": "Kotak",
      "kotakbank.com": "Kotak",
      "idfcfirstbank.com": "IDFC FIRST Bank",
      "idfcfirst.bank.in": "IDFC FIRST Bank",
      "yesbank.in": "Yes Bank",
      "yes.bank.in": "Yes Bank",
      "indusind.com": "IndusInd Bank",
      "indusind.bank.in": "IndusInd Bank",
      "aubank.in": "AU Bank",
      "au.bank.in": "AU Bank",
      "federalbank.co.in": "Federal Bank",
      "federal.bank.in": "Federal Bank",
      "rblbank.com": "RBL Bank",
      "rbl.bank.in": "RBL Bank",
      "ippbonline.com": "India Post Payments Bank",
      "ippb.bank.in": "India Post Payments Bank",
      "hsbc.co.in": "HSBC",
      "hsbc.bank.in": "HSBC",
      "sc.com": "Standard Chartered",
      "bankofbaroda.in": "Bank of Baroda",
      "bankofbaroda.com": "Bank of Baroda",
      "bankofbaroda.bank.in": "Bank of Baroda",
      "pnb.co.in": "PNB",
      "pnb.bank.in": "PNB",
      "canarabank.com": "Canara Bank",
      "canarabank.bank.in": "Canara Bank",
      "unionbankofindia.co.in": "Union Bank",
      "unionbankofindia.bank.in": "Union Bank",
      "dbs.com": "DBS Bank",
      "dbs.bank.in": "DBS Bank",
      "bankofindia.co.in": "Bank of India",
      "boi.bank.in": "Bank of India",
      "indianbank.in": "Indian Bank",
      "indianbank.bank.in": "Indian Bank",
      "iob.in": "Indian Overseas Bank",
      "idbibank.in": "IDBI Bank",
      "idbi.bank.in": "IDBI Bank",
      "bandhanbank.com": "Bandhan Bank",
      "equitasbank.com": "Equitas Bank",
      "ucobank.com": "UCO Bank",
      "southindianbank.com": "South Indian Bank",
      "karnatakabank.com": "Karnataka Bank",
      "kvb.co.in": "Karur Vysya Bank",
      "csb.co.in": "CSB Bank",
      "janabank.com": "Jana Bank",
      "ujjivansfb.in": "Ujjivan Bank",
      "airtelbank.com": "Airtel Payments Bank",
      "paytmbank.com": "Paytm Payments Bank",
      "fi.money": "Fi",
      "jupiter.money": "Jupiter",
    },
  ],
  [
    "card",
    {
      "sbicard.com": "SBI Card",
      "americanexpress.com": "American Express",
      "americanexpress.co.in": "American Express",
      "aexp.com": "American Express",
      "getonecard.app": "OneCard",
      "bobcard.co.in": "BOBCARD",
      "scapia.cards": "Scapia",
    },
  ],
  [
    "wallet",
    {
      "paytm.com": "Paytm",
      "phonepe.com": "PhonePe",
      "mobikwik.com": "MobiKwik",
      "amazonpay.in": "Amazon Pay",
      "freecharge.in": "Freecharge",
      "ihmcl.com": "FASTag",
    },
  ],
  [
    "travel",
    {
      "goindigo.in": "IndiGo",
      "airindia.com": "Air India",
      "airindia.in": "Air India",
      "airindiaexpress.com": "Air India Express",
      "akasaair.com": "Akasa Air",
      "spicejet.com": "SpiceJet",
      "irctc.co.in": "IRCTC",
      "makemytrip.com": "MakeMyTrip",
      "goibibo.com": "Goibibo",
      "cleartrip.com": "Cleartrip",
      "easemytrip.com": "EaseMyTrip",
      "ixigo.com": "ixigo",
      "yatra.com": "Yatra",
      "booking.com": "Booking.com",
      "agoda.com": "Agoda",
      "airbnb.com": "Airbnb",
      "airbnb.co.in": "Airbnb",
      "oyorooms.com": "OYO",
      "oyo.com": "OYO",
      "tajhotels.com": "Taj Hotels",
      "marriott.com": "Marriott",
      "redbus.in": "redBus",
      "abhibus.com": "AbhiBus",
      "zoomcar.com": "Zoomcar",
      "expedia.com": "Expedia",
      "expedia.co.in": "Expedia",
    },
  ],
  [
    "events",
    {
      "bookmyshow.com": "BookMyShow",
      "insider.in": "Insider",
      "district.in": "District",
    },
  ],
  [
    "bills",
    {
      "netflix.com": "Netflix",
      "spotify.com": "Spotify",
      "primevideo.com": "Prime Video",
      "hotstar.com": "JioHotstar",
      "youtube.com": "YouTube",
      "airtel.in": "Airtel",
      "airtel.com": "Airtel",
      "jio.com": "Jio",
      "myvi.in": "Vi",
      "actcorp.in": "ACT Fibernet",
      "tatapower.com": "Tata Power",
      "adanielectricity.com": "Adani Electricity",
      "bescom.co.in": "BESCOM",
      "tatasky.com": "Tata Play",
      "tataplay.com": "Tata Play",
      "cult.fit": "cult.fit",
      "apple.com": "Apple",
    },
  ],
  [
    "merchant",
    {
      "swiggy.in": "Swiggy",
      "zomato.com": "Zomato",
      "zeptonow.com": "Zepto",
      "blinkit.com": "Blinkit",
      "bigbasket.com": "bigbasket",
      "amazon.in": "Amazon",
      "flipkart.com": "Flipkart",
      "myntra.com": "Myntra",
      "nykaa.com": "Nykaa",
      "uber.com": "Uber",
      "olacabs.com": "Ola",
      "rapido.bike": "Rapido",
      "cred.club": "CRED",
    },
  ],
  [
    "invest",
    {
      "zerodha.com": "Zerodha",
      "zerodha.net": "Zerodha",
      "groww.in": "Groww",
      "kuvera.in": "Kuvera",
      "indmoney.com": "INDmoney",
      "upstox.com": "Upstox",
      "camsonline.com": "CAMS",
      "kfintech.com": "KFintech",
      "mfcentral.com": "MF Central",
      "paytmmoney.com": "Paytm Money",
      "angelone.in": "Angel One",
      "dhan.co": "Dhan",
      "icicidirect.com": "ICICI Direct",
    },
  ],
  [
    "lender",
    {
      "bajajfinserv.in": "Bajaj Finserv",
      "tatacapital.com": "Tata Capital",
      "adityabirlacapital.com": "Aditya Birla Capital",
      "mahindrafinance.com": "Mahindra Finance",
      "lichousing.com": "LIC Housing Finance",
      "ltfs.com": "L&T Finance",
      "iifl.com": "IIFL Finance",
      "muthootgroup.com": "Muthoot Finance",
      "hdfcsales.com": "HDFC Bank",
    },
  ],
  [
    "insurance",
    {
      "licindia.in": "LIC",
      "hdfclife.com": "HDFC Life",
      "iciciprulife.com": "ICICI Prudential Life",
      "maxlifeinsurance.com": "Max Life",
      "sbilife.co.in": "SBI Life",
      "starhealth.in": "Star Health",
      "acko.com": "ACKO",
      "godigit.com": "Digit Insurance",
      "careinsurance.com": "Care Health",
      "nivabupa.com": "Niva Bupa",
      "tataaig.com": "Tata AIG",
      "icicilombard.com": "ICICI Lombard",
      "policybazaar.com": "Policybazaar",
    },
  ],
];

const PROMO = new Set([
  "mailers",
  "mailer",
  "promomail",
  "promo",
  "promotions",
  "offers",
  "offer",
  "marketing",
  "news",
  "newsletter",
  "digest",
  "infoemails",
  "campaign",
  "engage",
]);

/** Longest suffix first, so a sub-domain finds its own brand. */
const ALL = T.flatMap(([kind, table]) => Object.entries(table).map(([domain, name]) => ({ domain, name, kind }))).sort(
  (a, b) => b.domain.length - a.domain.length,
);

export function senderOf(domain: string): Sender {
  const d = domain.toLowerCase().replace(/\.+$/, "");
  const hit = ALL.find((e) => d === e.domain || d.endsWith(`.${e.domain}`));
  const first = d.split(".")[0] ?? "";
  const promo = d.split(".").length > 2 && PROMO.has(first);
  return hit ? { name: hit.name, kind: hit.kind, domain: d, promo } : { name: d, kind: null, domain: d, promo };
}

/** Who a mail is from: the signing domain when the receiving server proved one, else the `From` address. */
export function whoSent(from: string, signedBy?: string): Sender {
  if (signedBy) {
    const signed = senderOf(signedBy);
    const shown = senderOf(domainOf(from));
    // A known brand in `From` signed by somebody else is a look-alike: it tells us nothing.
    if (shown.kind && signed.name !== shown.name) return { ...signed, kind: null };
    return signed;
  }
  return senderOf(domainOf(from));
}

/** Sender words Gmail's `from:` matches, for the narrow search. */
export const SEARCH_SENDERS: string[] = [...new Set(ALL.map((e) => e.domain))];
