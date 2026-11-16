"""Synthetic CAS statement text and an in-test encrypted-PDF builder (#359).

SYNTHETIC: every statement below is invented for tests. The layouts follow the
public NSDL e-CAS, CDSL CAS and CAMS/KFintech CAS formats as text extraction
reads them (one table row per line, long scheme names wrapping onto the next
line, the rupee sign sometimes lost), but the names, PAN, DP/client ids, folios
and amounts are fake. ISINs are real-format with valid check digits. Replace or
extend with an anonymised real statement when one is exported (ADR-0055
Addendum #2 prefers real fixtures).

Every value obeys units x price = value to the paisa, which is what the parser
checks.
"""

from __future__ import annotations

from io import BytesIO

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

PAN = "ABCDE1234F"  # synthetic  # pragma: allowlist secret

NSDL_ECAS = """\
NSDL Consolidated Account Statement
SYNTHETIC SAMPLE - NOT A REAL STATEMENT
CAS ID : NSDL0000000001
Statement for the period from 01-Oct-2026 to 31-Oct-2026
ASHA RAO
FLAT 4B, SAMPLE APARTMENTS, HYDERABAD 500001
PAN : ABCDE1234F
Summary of value of holdings as on 31-Oct-2026
Account Type Account Details No. of ISINs / Schemes Value in ₹
NSDL Demat Account ZERODHA BROKING LIMITED DP ID: IN303028 Client ID: 12345678 4 3,30,474.50
CDSL Demat Account GROWW INVEST TECH PRIVATE LIMITED BO ID: 1208160000000001 1 51,372.00
Mutual Fund Folios 2 Folios 2 3,45,987.25
Grand Total 7,27,833.75
NSDL Demat Account
ZERODHA BROKING LIMITED
DP ID: IN303028 Client ID: 12345678
Equities (E)
ISIN Security Current Bal. Safekeep Bal. Pledged Bal. Free Bal. Market Price / Face Value Value in ₹
INE002A01018 RELIANCE INDUSTRIES LIMITED 25 0 0 25 2,850.50 71,262.50
INE009A01021 INFOSYS LIMITED 40 0 0 40 1,612.35 64,494.00
Sub Total 1,35,756.50
Mutual Funds (M)
ISIN ISIN Description Current Bal. Free Bal. NAV Value in ₹
INF204KB14I2 NIPPON INDIA ETF NIFTY BEES 500 500 268.45 1,34,225.00
Sub Total 1,34,225.00
Government Securities (G)
IN0020230085 SGB 2.50% 2031 SR-IV 10 10 6,049.30 60,493.00
Sub Total 60,493.00
Total 3,30,474.50
CDSL Demat Account
GROWW INVEST TECH PRIVATE LIMITED
BO ID: 1208160000000001
Equities
ISIN Security Current Bal. Frozen Bal. Pledge Bal. Free Bal. Market Price Value
INE040A01034 HDFC BANK LIMITED 30 0 0 30 1,712.40 51,372.00
Total 51,372.00
Mutual Fund Folios (F)
ISIN UCC Description Folio No. No. of Units Average Cost Per Units (₹) Total Cost (₹) NAV (₹) Current Value (₹) Unrealised Profit/(Loss) (₹) Annualised Return (%)
INF179K01VC4 MFHDFC0123 HDFC FLEXI CAP FUND - DIRECT PLAN - GROWTH 12345678/12 102.702 1,752.6143 1,79,996.99 1,850.2345 1,90,022.78 10,025.79 8.12
INF846K01EW2 MFAXIS0456 AXIS BLUECHIP FUND - DIRECT PLAN -
GROWTH 9123456789 2,931.112 46.0475 1,34,970.38 53.21 1,55,964.47 20,994.09 11.40
Total 3,45,987.25
Grand Total 7,27,833.75
Notes: Values are based on the closing price/NAV as on 31-Oct-2026.
"""

# What the NSDL statement above holds (name, isin, kind, units, value_minor, account_ref).
NSDL_EXPECTED = [
    ("RELIANCE INDUSTRIES LIMITED", "INE002A01018", "equity", "25", 7_126_250, "IN303028-12345678"),
    ("INFOSYS LIMITED", "INE009A01021", "equity", "40", 6_449_400, "IN303028-12345678"),
    ("NIPPON INDIA ETF NIFTY BEES", "INF204KB14I2", "etf", "500", 13_422_500, "IN303028-12345678"),
    ("SGB 2.50% 2031 SR-IV", "IN0020230085", "bond", "10", 6_049_300, "IN303028-12345678"),
    ("HDFC BANK LIMITED", "INE040A01034", "equity", "30", 5_137_200, "1208160000000001"),
    (
        "HDFC FLEXI CAP FUND - DIRECT PLAN - GROWTH",
        "INF179K01VC4",
        "mutual_fund",
        "102.702",
        19_002_278,
        "12345678/12",
    ),
    (
        "AXIS BLUECHIP FUND - DIRECT PLAN - GROWTH",
        "INF846K01EW2",
        "mutual_fund",
        "2931.112",
        15_596_447,
        "9123456789",
    ),
]

CAMS_CAS = """\
Consolidated Account Statement
CAMS + KFintech
SYNTHETIC SAMPLE - NOT A REAL STATEMENT
01-Apr-2026 To 31-Oct-2026
Email Id: owner@example.com
ASHA RAO
FLAT 4B, SAMPLE APARTMENTS, HYDERABAD 500001
PORTFOLIO SUMMARY
Mutual Fund Cost Value Market Value
HDFC Mutual Fund 1,79,996.99 1,90,022.78
Axis Mutual Fund 1,34,970.38 1,55,964.47
Franklin Templeton Mutual Fund 0.00 0.00
Total 3,14,967.37 3,45,987.25
HDFC Mutual Fund
Folio No: 12345678 / 12 PAN: ABCDE1234F KYC: OK PAN: OK
ASHA RAO
Nominee 1: SAMPLE NOMINEE
B92Z-HDFC Flexi Cap Fund - Direct Plan - Growth (Non-Demat) - ISIN: INF179K01VC4(Advisor: DIRECT) Registrar : CAMS
Opening Unit Balance: 100.000
05-Oct-2026 Purchase - Systematic - Instalment 5/60 5,000.00 2.702 1,850.4900 102.702
05-Oct-2026 *** Stamp Duty *** 0.25
Closing Unit Balance: 102.702 NAV on 31-Oct-2026: INR 1,850.2345 Total Cost Value: 1,79,996.99 Market Value on 31-Oct-2026: INR 1,90,022.78
Axis Mutual Fund
Folio No: 9123456789 PAN: ABCDE1234F KYC: OK PAN: OK
ASHA RAO
128EGDGG-Axis Bluechip Fund - Direct Growth - ISIN: INF846K01EW2(Advisor: DIRECT) Registrar :
KFINTECH
Opening Unit Balance: 2,931.112
No transactions during the period
Closing Unit Balance: 2,931.112 NAV on 31-Oct-2026: INR 53.21 Total Cost Value: 1,34,970.38
Market Value on 31-Oct-2026: INR 1,55,964.47
Franklin Templeton Mutual Fund
Folio No: 55501234 PAN: ABCDE1234F KYC: OK PAN: OK
F023-Franklin India Liquid Fund - Direct Growth - ISIN: INF090I01JR0(Advisor: DIRECT) Registrar : CAMS
Opening Unit Balance: 0.000
Closing Unit Balance: 0.000 NAV on 31-Oct-2026: INR 3,800.12 Total Cost Value: 0.00 Market Value on 31-Oct-2026: INR 0.00
"""

CAMS_EXPECTED = [
    (
        "HDFC Flexi Cap Fund - Direct Plan - Growth",
        "INF179K01VC4",
        "mutual_fund",
        "102.702",
        19_002_278,
        "12345678/12",
    ),
    (
        "Axis Bluechip Fund - Direct Growth",
        "INF846K01EW2",
        "mutual_fund",
        "2931.112",
        15_596_447,
        "9123456789",
    ),
]


def _escape(line: str) -> str:
    return line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_pdf(text: str, *, password: str | None = None, lines_per_page: int = 60) -> bytes:
    """A real PDF whose pages carry ``text`` line by line, optionally AES-256 encrypted.

    Helvetica's WinAnsi encoding has no rupee sign, so ``₹`` is written as ``Rs``
    (the way some statements' text extraction reads it anyway).
    """
    writer = PdfWriter()
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    font_ref = writer._add_object(font)
    lines = text.replace("₹", "Rs").splitlines()
    for start in range(0, max(len(lines), 1), lines_per_page):
        page = writer.add_blank_page(width=842, height=1191)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})}
        )
        chunk = lines[start : start + lines_per_page]
        ops = ["BT", "/F1 7 Tf", "9 TL", "20 1170 Td"]
        for line in chunk:
            ops.append(f"({_escape(line)}) Tj T*")
        ops.append("ET")
        stream = DecodedStreamObject()
        stream.set_data("\n".join(ops).encode("latin-1"))
        page[NameObject("/Contents")] = writer._add_object(stream)
    if password is not None:
        writer.encrypt(user_password=password, owner_password=None, algorithm="AES-256")
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


# --- Real-statement shapes (#359 review probes) ---------------------------------
#
# SYNTHETIC, but in the messy shape real pypdf text has: headings that lost
# their spaces, a demat account id glued together, a row whose cells each sit
# on their own line, a folio-table row whose NAV and value wrapped onto the next
# line (so its first line alone "proves" units x average cost = total cost), a
# fund in loss with a negative P/L and a glued rupee sign, a bracketed P/L with
# an NA return, spaced folios ("12345678 / 12") and a stock-symbol column.

NSDL_MESSY = """\
ConsolidatedAccountStatement
SYNTHETIC SAMPLE - NOT A REAL STATEMENT
Statement for the period from 01-Oct-2026 to 31-Oct-2026
PAN : ABCDE1234F
Summary of value of holdings as on 31-Oct-2026
NSDL Demat Account
ZERODHA BROKING LIMITED
DPID:IN303028ClientID:12345678
Equities(E)
ISIN
Security
Current Bal.
Safekeep Bal.
Pledged Bal.
Free Bal.
Market Price
Value in ₹
INE002A01018
RELIANCE INDUSTRIES
LIMITED
25
0
0
25
2,850.50
71,262.50
SubTotal
71,262.50
Page 1 of 3
CDSL Demat Account
GROWW INVEST TECH PRIVATE LIMITED
BO ID :
1208160000000001
Equities
ISIN Stock Symbol Company Name Face Value No. of Shares Market Price Value
INE040A01034 HDFCBANK HDFC BANK LIMITED 1.00 30 1,712.40 ₹51,372.00
SubTotal 51,372.00
MutualFundFolios(F)
ISIN UCC Description Folio No. No. of Units Average
Cost Per Units (₹) Total Cost (₹) NAV (₹) Current Value (₹) Unrealised Profit/(Loss) (₹) Annualised Return (%)
INF179K01VC4 MFHDFC0123 HDFC FLEXI CAP FUND - DIRECT PLAN - GROWTH 12345678 / 12 102.702 1,752.6143 1,79,996.99
1,850.2345 1,90,022.78 10,025.79 8.12
INF846K01EW2 MFAXIS0456 AXIS BLUECHIP FUND - DIRECT PLAN - GROWTH 9123456789 2,931.112 53.2100 ₹1,55,964.47 46.0475 ₹1,34,970.38 -20,994.09 -6.30
INF879O01027 MFPPFS0789 PARAG PARIKH FLEXI CAP FUND - DIRECT PLAN - GROWTH 55501234 / 01 500.000 80.0000 40,000.00 75.50 37,750.00 (2,250.00) NA
Page 2 of 3
INF769K01010
MFMIRA0111
MIRAE ASSET LARGE CAP FUND -
DIRECT PLAN - GROWTH
7788990011 / 0
1,000.500
90.0000
90,045.00
100.0000
1,00,050.00
10,005.00
11.11
Total 4,62,793.16
GrandTotal 5,85,427.66
"""

NSDL_MESSY_EXPECTED = [
    ("RELIANCE INDUSTRIES LIMITED", "INE002A01018", "equity", "25", 7_126_250, "IN303028-12345678"),
    ("HDFC BANK LIMITED", "INE040A01034", "equity", "30", 5_137_200, "1208160000000001"),
    (
        "HDFC FLEXI CAP FUND - DIRECT PLAN - GROWTH",
        "INF179K01VC4",
        "mutual_fund",
        "102.702",
        19_002_278,
        "12345678/12",
    ),
    (
        "AXIS BLUECHIP FUND - DIRECT PLAN - GROWTH",
        "INF846K01EW2",
        "mutual_fund",
        "2931.112",
        13_497_038,
        "9123456789",
    ),
    (
        "PARAG PARIKH FLEXI CAP FUND - DIRECT PLAN - GROWTH",
        "INF879O01027",
        "mutual_fund",
        "500.000",
        3_775_000,
        "55501234/01",
    ),
    (
        "MIRAE ASSET LARGE CAP FUND - DIRECT PLAN - GROWTH",
        "INF769K01010",
        "mutual_fund",
        "1000.500",
        10_005_000,
        "7788990011/0",
    ),
]
NSDL_MESSY_TOTAL = 58_542_766

CAMS_MESSY = """\
ConsolidatedAccountStatement
SYNTHETIC SAMPLE - NOT A REAL STATEMENT
01-Apr-2026 To 31-Oct-2026
PORTFOLIO SUMMARY
Mutual Fund Cost Value Market Value
Total 3,14,967.37 3,45,987.25
HDFC Mutual Fund
Folio No: 12345678 / 12 PAN: ABCDE1234F KYC: OK
B92Z-HDFC Flexi Cap Fund - Direct Plan - Growth (Non-Demat) -
ISIN: INF179K01VC4(Advisor: DIRECT) Registrar : CAMS
Opening Unit Balance: 100.000
Closing Unit Balance:
102.702
NAV on 31-Oct-2026:
INR1,850.2345
Total Cost Value: 1,79,996.99
Market Value on 31-Oct-2026: ₹1,90,022.78
Axis Mutual Fund
Folio No:
9123456789 PAN: ABCDE1234F KYC: OK
128EGDGG-Axis Bluechip Fund - Direct Growth - ISIN:INF846K01EW2(Advisor: DIRECT)
ClosingUnitBalance: 2,931.112 NAV on 31-Oct-2026: INR 53.21 Total Cost Value: 1,34,970.38
Market Value on 31-Oct-2026: INR 1,55,964.47
Franklin Templeton Mutual Fund
Folio No: 55501234 PAN: ABCDE1234F
F023-Franklin India Liquid Fund - Direct Growth - ISIN: INF090I01JR0
Closing Unit Balance: 0.000 NAV on 31-Oct-2026: NA Market Value on 31-Oct-2026: NA
"""

CAMS_MESSY_EXPECTED = [
    (
        "HDFC Flexi Cap Fund - Direct Plan - Growth",
        "INF179K01VC4",
        "mutual_fund",
        "102.702",
        19_002_278,
        "12345678/12",
    ),
    (
        "Axis Bluechip Fund - Direct Growth",
        "INF846K01EW2",
        "mutual_fund",
        "2931.112",
        15_596_447,
        "9123456789",
    ),
]
CAMS_MESSY_TOTAL = 34_598_725
