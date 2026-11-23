"""Who may move money in the ledger: the DKIM sender allowlists (#354).

The other half of the trust boundary. A money-moving email is believed only when
Gmail's own ``Authentication-Results`` says a domain on :data:`BANK_DKIM_DOMAINS`
signed it (``dkim_domain`` on the evidence, #353). The display ``From`` is never
consulted: anyone can write ``HDFC Bank <alerts@hdfcbank.net>``, and mail with no
Google-added ``Authentication-Results`` already has ``dkim_domain = NULL``.

A domain matches itself or any subdomain (``alerts.hdfcbank.net``), never a
look-alike (``hdfcbank.net.evil.com``, ``evilhdfcbank.net``). Investment
platforms and registrars are their own class: trusted for an investment
confirmation only, never for a bank debit. Merchants are trusted only to
describe their own receipts, which never book on their own.

Trust is "the DKIM domain is on the list", deliberately **not** "the DKIM domain
is aligned with From": real HSBC alerts come From ``custcomm.hsbc.bank.in`` but are
signed by ``hsbc.com`` (owner mailbox, 16 Nov 2026). Every other bank's DKIM domain
equalled its From domain there, mostly the RBI ``.bank.in`` domains.

Payment apps and lenders (CRED, Bajaj Finserv) describe money a bank already
alerted on; they are merchants here and never book on their own. A lender on
:data:`LENDER_DKIM_DOMAINS` is believed for one more thing: the figures of its own
loan report (#541, :func:`loan_signer`). A wallet on :data:`WALLET_DKIM_DOMAINS`
(Amazon Pay) is believed for one thing too: money in or out of its own balance, booked
only on its own ``wallet`` account (#544, :func:`wallet_signer`), never on a bank or
card account. Pairing a CRED
card-bill payment with the card's "payment received" is transfer pairing (#355).

This is not the Gmail *search* allowlist (``gmail_query.SENDER_ALLOWLIST``): that
one decides what is worth reading; this one decides what is believed.
"""

from __future__ import annotations

# (domain, institution display name). One constant, so a review sees every bank
# Jarvis believes in one place. ``.bank.in`` is the RBI-mandated bank domain.
BANK_DKIM_DOMAINS: dict[str, str] = {
    "hdfcbank.net": "HDFC Bank",
    "hdfcbank.com": "HDFC Bank",
    "hdfcbank.bank.in": "HDFC Bank",
    "hdfc.bank.in": "HDFC Bank",
    "icicibank.com": "ICICI Bank",
    "icici.bank.in": "ICICI Bank",
    "icicibank.bank.in": "ICICI Bank",
    "axisbank.com": "Axis Bank",
    "axis.bank.in": "Axis Bank",
    "axisbank.bank.in": "Axis Bank",
    "sbi.co.in": "SBI",
    "sbi.bank.in": "SBI",
    "sbicard.com": "SBI Card",
    "kotak.com": "Kotak Mahindra Bank",
    "kotak.bank.in": "Kotak Mahindra Bank",
    "kotakbank.com": "Kotak Mahindra Bank",
    "utkarsh.bank": "Utkarsh Small Finance Bank",
    "utkarshbank.com": "Utkarsh Small Finance Bank",
    "utkarsh.bank.in": "Utkarsh Small Finance Bank",
    "idfcfirstbank.com": "IDFC FIRST Bank",
    "idfcfirst.bank.in": "IDFC FIRST Bank",
    "yesbank.in": "Yes Bank",
    "yes.bank.in": "Yes Bank",
    "indusind.com": "IndusInd Bank",
    "indusind.bank.in": "IndusInd Bank",
    "aubank.in": "AU Small Finance Bank",
    "au.bank.in": "AU Small Finance Bank",
    "federalbank.co.in": "Federal Bank",
    "federal.bank.in": "Federal Bank",
    "rblbank.com": "RBL Bank",
    "rbl.bank.in": "RBL Bank",
    "indiapost.gov.in": "India Post",
    "ippbonline.com": "India Post Payments Bank",
    "ippbonline.in": "India Post Payments Bank",
    "ippb.bank.in": "India Post Payments Bank",
    "hsbc.co.in": "HSBC",
    "hsbc.bank.in": "HSBC",
    "hsbc.com": "HSBC",
    "sc.com": "Standard Chartered",
    "bankofbaroda.in": "Bank of Baroda",
    "bankofbaroda.com": "Bank of Baroda",
    "bankofbaroda.bank.in": "Bank of Baroda",
    "pnb.co.in": "Punjab National Bank",
    "pnb.bank.in": "Punjab National Bank",
    "canarabank.com": "Canara Bank",
    "canarabank.bank.in": "Canara Bank",
    "unionbankofindia.co.in": "Union Bank of India",
    "unionbankofindia.bank.in": "Union Bank of India",
    "dbs.com": "DBS Bank",
    "dbs.bank.in": "DBS Bank",
    "bankofindia.co.in": "Bank of India",
    "boi.bank.in": "Bank of India",
    "indianbank.in": "Indian Bank",
    "indianbank.bank.in": "Indian Bank",
    "iob.in": "Indian Overseas Bank",
    "iob.bank.in": "Indian Overseas Bank",
    "idbibank.in": "IDBI Bank",
    "idbi.bank.in": "IDBI Bank",
    "bandhanbank.com": "Bandhan Bank",
    "bandhan.bank.in": "Bandhan Bank",
    "equitasbank.com": "Equitas Small Finance Bank",
    "equitas.bank.in": "Equitas Small Finance Bank",
    "bobcard.co.in": "BOBCARD",
    "centralbankofindia.co.in": "Central Bank of India",
    "centralbank.bank.in": "Central Bank of India",
    "ucobank.com": "UCO Bank",
    "uco.bank.in": "UCO Bank",
    "psbindia.com": "Punjab & Sind Bank",
    "psb.bank.in": "Punjab & Sind Bank",
    "southindianbank.com": "South Indian Bank",
    "southindianbank.bank.in": "South Indian Bank",
    "karnatakabank.com": "Karnataka Bank",
    "karnatakabank.bank.in": "Karnataka Bank",
    "kvb.co.in": "Karur Vysya Bank",
    "kvb.bank.in": "Karur Vysya Bank",
    "csb.co.in": "CSB Bank",
    "csb.bank.in": "CSB Bank",
    "janabank.com": "Jana Small Finance Bank",
    "jana.bank.in": "Jana Small Finance Bank",
    "ujjivansfb.in": "Ujjivan Small Finance Bank",
    "ujjivan.bank.in": "Ujjivan Small Finance Bank",
    "suryodaybank.com": "Suryoday Small Finance Bank",
    "suryoday.bank.in": "Suryoday Small Finance Bank",
    "finobank.com": "Fino Payments Bank",
    "fino.bank.in": "Fino Payments Bank",
    "airtelbank.com": "Airtel Payments Bank",
    "airtel.bank.in": "Airtel Payments Bank",
    "paytmbank.com": "Paytm Payments Bank",
    "paytmpayments.bank.in": "Paytm Payments Bank",
    "americanexpress.com": "American Express",
    "americanexpress.co.in": "American Express",
    "aexp.com": "American Express",
}

# Brokers, fund platforms, registrars and depositories: trusted for their own
# investment confirmations only (a SIP/top-up books only when it pairs with a
# verified bank debit).
INVESTMENT_DKIM_DOMAINS: dict[str, str] = {
    "zerodha.com": "Zerodha",
    "zerodha.net": "Zerodha",
    "groww.in": "Groww",
    "vestedfinance.com": "Vested",
    "vestedfinance.co": "Vested",
    "vested.co.in": "Vested",
    "coindcx.com": "CoinDCX",
    "indmoney.com": "INDmoney",
    "camsonline.com": "CAMS",
    "kfintech.com": "KFintech",
    "nsdl.co.in": "NSDL",
    "nsdl.com": "NSDL",
    "cdslindia.com": "CDSL",
    "cdslstatement.com": "CDSL",
    "mfcentral.com": "MF Central",
    "kuvera.in": "Kuvera",
    "upstox.com": "Upstox",
    "icicidirect.com": "ICICI Direct",
    "paytmmoney.com": "Paytm Money",
    "angelone.in": "Angel One",
    "dhan.co": "Dhan",
    "npscra.nsdl.co.in": "NPS",
}

# Merchants that send receipts (#356 enriches a matching bank debit from them).
MERCHANT_DKIM_DOMAINS: dict[str, str] = {
    "swiggy.in": "Swiggy",
    "swiggy.com": "Swiggy",
    "zomato.com": "Zomato",
    "zeptonow.com": "Zepto",
    "zepto.co.in": "Zepto",
    "blinkit.com": "Blinkit",
    "bigbasket.com": "bigbasket",
    "amazon.in": "Amazon",
    "amazon.com": "Amazon",
    "amazonpay.in": "Amazon Pay",
    "primevideo.com": "Prime Video",
    "flipkart.com": "Flipkart",
    "uber.com": "Uber",
    "olacabs.com": "Ola",
    "rapido.bike": "Rapido",
    "agoda.com": "Agoda",
    "booking.com": "Booking.com",
    "makemytrip.com": "MakeMyTrip",
    "goibibo.com": "Goibibo",
    "irctc.co.in": "IRCTC",
    "goindigo.in": "IndiGo",
    "airindia.com": "Air India",
    "bookmyshow.com": "BookMyShow",
    "myntra.com": "Myntra",
    "nykaa.com": "Nykaa",
    "apple.com": "Apple",
    "google.com": "Google",
    "netflix.com": "Netflix",
    "spotify.com": "Spotify",
    "airtel.in": "Airtel",
    "airtel.com": "Airtel",
    "jio.com": "Jio",
    "cred.club": "CRED",
}

# Lenders that are not banks (#541, ADR-0057): trusted to state a loan's figures in
# their own report (``loan_signer``), never to book money (``sender_class`` is
# ``merchant``). One line per lender: its mail-signing domain and display name, the
# name ``statement_patterns.LENDER_BY_INSTITUTION`` keys its password formats on.
# Domains are the lenders' own customer-care mail domains (checked Nov 2026).
LENDER_DKIM_DOMAINS: dict[str, str] = {
    "bajajfinserv.in": "Bajaj Finserv",
    "tatacapital.com": "Tata Capital",
    "adityabirlacapital.com": "Aditya Birla Capital",
    "mahindrafinance.com": "Mahindra Finance",
    "lichousing.com": "LIC Housing Finance",
    "ltfs.com": "L&T Finance",
    "iifl.com": "IIFL Finance",
    "muthootgroup.com": "Muthoot Finance",
}


# Stored-value wallets (#544): trusted to describe payments from, and refunds into,
# their own balance, booked only on the owner's wallet account of this name (never a
# bank or card account). ``sender_class`` stays ``merchant``: everything else such a
# sender mails is a receipt at most.
WALLET_DKIM_DOMAINS: dict[str, str] = {
    "amazonpay.in": "Amazon Pay",
}
WALLET_INSTITUTIONS = frozenset(WALLET_DKIM_DOMAINS.values())


# Card issuers and lenders that sign mail as a "bank" here but hold no savings
# account: a digit-less alert from them never names the owner's bank account.
NON_BANK_INSTITUTIONS = frozenset({"SBI Card", "Bajaj Finserv"})


def _lookup(domain: str | None, table: dict[str, str]) -> str | None:
    if not domain:
        return None
    domain = domain.lower().strip(".")
    # Longest suffix first, so ``npscra.nsdl.co.in`` beats ``nsdl.co.in``.
    for candidate in sorted(table, key=len, reverse=True):
        if domain == candidate or domain.endswith("." + candidate):
            return table[candidate]
    return None


def sender_class(dkim_domain: str | None) -> str | None:
    """``bank`` | ``investment`` | ``merchant`` for a DKIM domain, else ``None``."""
    if _lookup(dkim_domain, BANK_DKIM_DOMAINS):
        return "bank"
    if _lookup(dkim_domain, INVESTMENT_DKIM_DOMAINS):
        return "investment"
    if _lookup(dkim_domain, MERCHANT_DKIM_DOMAINS) or _lookup(dkim_domain, LENDER_DKIM_DOMAINS):
        return "merchant"  # a lender never books an expense on its own
    return None


def institution_for_domain(dkim_domain: str | None) -> str | None:
    """The display name of whoever signed the mail (a bank, platform or merchant)."""
    return (
        _lookup(dkim_domain, BANK_DKIM_DOMAINS)
        or _lookup(dkim_domain, INVESTMENT_DKIM_DOMAINS)
        or _lookup(dkim_domain, MERCHANT_DKIM_DOMAINS)
        or _lookup(dkim_domain, LENDER_DKIM_DOMAINS)
    )


def loan_signer(dkim_domain: str | None) -> str | None:
    """The bank or lender that may state a loan's figures (ADR-0057), else ``None``.

    Its display name is the loan account's institution; the report's own lender name
    never is.
    """
    return _lookup(dkim_domain, BANK_DKIM_DOMAINS) or _lookup(dkim_domain, LENDER_DKIM_DOMAINS)


def wallet_signer(dkim_domain: str | None) -> str | None:
    """The wallet whose own balance this mail may move (#544), else ``None``.

    Its display name is the wallet account's name and institution; the mail can book
    on that account only.
    """
    return _lookup(dkim_domain, WALLET_DKIM_DOMAINS)
