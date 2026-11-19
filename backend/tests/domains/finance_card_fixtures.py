"""Synthetic card-statement text and the fake Statement identity (#528).

SYNTHETIC: every statement below is invented for tests. The layouts follow how
text extraction reads an HDFC and an ICICI credit-card statement (header rows over
value rows, a lost rupee sign, a reward-points column on ICICI rows) but the names,
PAN, card numbers and amounts are fake. Replace or extend with an anonymised real
statement when one is exported (ADR-0055 Addendum #2 prefers real fixtures).

The PAN, name and date of birth are deliberately recognisable so a test can assert
they appear in no response, log, prompt or row.
"""

from __future__ import annotations

from datetime import date

FAKE_FIRST = "Zorblax"
FAKE_LAST = "Quillfeather"
FAKE_DOB = date(1991, 3, 7)
FAKE_DOB_ISO = "1991-03-07"
FAKE_PAN = "FAKEP1234X"  # synthetic  # pragma: allowlist secret
FAKE_SECRETS = (FAKE_FIRST, FAKE_LAST, FAKE_DOB_ISO, FAKE_PAN, "ZORB0703", "zorb0703", "07031991")

HDFC_PASSWORD = "ZORB0703"  # first four letters in capitals + DDMM  # pragma: allowlist secret
ICICI_PASSWORD = "zorb0703"  # first four letters in lower case + DDMM  # pragma: allowlist secret

HDFC_STATEMENT = """\
HDFC Bank Credit Cards
SYNTHETIC SAMPLE - NOT A REAL STATEMENT
Card Number: 4386 76XX XXXX 1234
Statement Date: 15/11/2026
Billing Period: 16 Oct, 2026 - 15 Nov, 2026
Payment Due Date: 05/12/2026
Total Dues Minimum Amount Due
C12,345.67 C617.00
Reward Points Summary
Opening Balance 1,200
Points Earned 250
Closing Balance: 1,450
Domestic Transactions
DATE TRANSACTION DESCRIPTION AMT
10/11/2026 SWIGGY BANGALORE 1,234.00
11/11/2026 ANNUAL FEE 2,500.00
11/11/2026 IGST-CI @18% 450.00
12/11/2026 CASHBACK CREDIT 150.00 Cr
13/11/2026 LATE PAYMENT FEE 500.00
13/11/2026 CGST-CI @9% 45.00
14/11/2026 PAYMENT RECEIVED 5,000.00 Cr
14/11/2026 ANNUAL FEE REVERSAL 2,500.00 Cr
Get 5% cashback on your next spend 99.00
"""

ICICI_STATEMENT = """\
ICICI Bank Credit Card Statement
SYNTHETIC SAMPLE - NOT A REAL STATEMENT
Credit Card No: 4315XXXXXXXX1001
Statement period : October 16, 2026 to November 15, 2026
Statement Date: November 15, 2026
Total Amount due: Rs. 8,765.43
Minimum Amount due: Rs. 440.00
Payment Due Date: December 5, 2026
Reward Points
Opening balance 800
Closing Balance 1,042
Date SerNo Transaction Details Reward Points Intl.# Amount (in Rs.)
10/11/2026 12345678901 AMAZON PAY INDIA 12 1,299.00
11/11/2026 12345678902 JOINING FEE 0 1,000.00
11/11/2026 12345678903 GST @ 18% 0 180.00
12/11/2026 12345678904 CASHBACK CREDITED 0 150.00 CR
13/11/2026 12345678905 BBPS PAYMENT RECEIVED 0 3,000.00 CR
"""
