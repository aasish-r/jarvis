"""Synthetic card-statement text, the fake identity and recorded model readings (#528, #543).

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

# A bank with no seed format and no parser of its own (#543 AC17): Axis Bank prints its
# own labels, "Dr" on every debit and the GST on its own row.
AXIS_STATEMENT = """\
Axis Bank Credit Card Statement
SYNTHETIC SAMPLE - NOT A REAL STATEMENT
Card No: 5241 XXXX XXXX 7788
Statement Generation Date 18/11/2026
Statement Period 19/10/2026 - 18/11/2026
Payment Due Date 08/12/2026
Total Payment Due 23,456.78 Dr
Minimum Payment Due 1,180.00 Dr
EDGE REWARD Points balance 3,210
Transaction Details
DATE TRANSACTION DETAILS AMOUNT (Rs.)
20/10/2026 FLIPKART INTERNET BANGALORE 3,499.00 Dr
02/11/2026 ANNUAL FEE 500.00 Dr
02/11/2026 GST ON ANNUAL FEE 90.00 Dr
05/11/2026 CASHBACK CREDITED 349.90 Cr
07/11/2026 BBPS PAYMENT RECEIVED 10,000.00 Cr
Earn 10% cashback on dining this weekend 250.00
"""
AXIS_PASSWORD = "ZORB0703"  # what the owner types or research finds  # pragma: allowlist secret

# --- Recorded model readings (#543): what the card reader's model returns -------------
# Each figure is copied as the statement prints it; the grounding step proves it.

HDFC_READING = {
    "is_card_statement": True,
    "period_start": "2026-10-16",
    "period_end": "2026-11-15",
    "statement_date": "2026-11-15",
    "due_on": "2026-12-05",
    "total_due": "12,345.67",
    "min_due": "617.00",
    "reward_points": "1,450",
    "lines": [
        {
            "kind": "annual_fee",
            "on": "2026-11-11",
            "description": "ANNUAL FEE",
            "amount": "2,500.00",
        },
        {"kind": "gst", "on": "2026-11-11", "description": "IGST-CI @18%", "amount": "450.00"},
        {
            "kind": "cashback",
            "on": "2026-11-12",
            "description": "CASHBACK CREDIT",
            "amount": "150.00",
        },
        {
            "kind": "late_fee",
            "on": "2026-11-13",
            "description": "LATE PAYMENT FEE",
            "amount": "500.00",
        },
        {"kind": "gst", "on": "2026-11-13", "description": "CGST-CI @9%", "amount": "45.00"},
        {
            "kind": "cashback",
            "on": "2026-11-14",
            "description": "ANNUAL FEE REVERSAL",
            "amount": "2,500.00",
        },
    ],
}

ICICI_READING = {
    "is_card_statement": True,
    "period_start": "2026-10-16",
    "period_end": "2026-11-15",
    "statement_date": "2026-11-15",
    "due_on": "2026-12-05",
    "total_due": "8,765.43",
    "min_due": "440.00",
    "reward_points": "1,042",
    "lines": [
        {
            "kind": "annual_fee",
            "on": "2026-11-11",
            "description": "JOINING FEE",
            "amount": "1,000.00",
        },
        {"kind": "gst", "on": "2026-11-11", "description": "GST @ 18%", "amount": "180.00"},
        {
            "kind": "cashback",
            "on": "2026-11-12",
            "description": "CASHBACK CREDITED",
            "amount": "150.00",
        },
    ],
}

AXIS_READING = {
    "is_card_statement": True,
    "period_start": "2026-10-19",
    "period_end": "2026-11-18",
    "statement_date": "2026-11-18",
    "due_on": "2026-12-08",
    "total_due": "23,456.78",
    "min_due": "1,180.00",
    "reward_points": "3,210",
    "lines": [
        {"kind": "annual_fee", "on": "2026-11-02", "description": "ANNUAL FEE", "amount": "500.00"},
        {"kind": "gst", "on": "2026-11-02", "description": "GST ON ANNUAL FEE", "amount": "90.00"},
        {
            "kind": "cashback",
            "on": "2026-11-05",
            "description": "CASHBACK CREDITED",
            "amount": "349.90",
        },
    ],
}

NOT_A_STATEMENT = {"is_card_statement": False}

# The line each fixture alone prints: how the fake model tells them apart.
READINGS = {
    "Billing Period:": HDFC_READING,
    "Statement period :": ICICI_READING,
    "Statement Generation Date": AXIS_READING,
}


class FakeCardLLM:
    """The card reader's model, recorded: returns the reading whose key is in the prompt.

    Records every prompt (to prove nothing private reaches it) and counts calls.
    """

    model = "recorded/card-statement"

    def __init__(self, readings: dict[str, dict] | None = None):
        self.readings = READINGS if readings is None else readings
        self.prompts: list[str] = []

    async def complete(self, prompt, response_model=None, system_prompt=None, temperature=None):
        self.prompts.append(f"{system_prompt}\n{prompt}")
        for key, reading in self.readings.items():
            if key in prompt:
                return response_model.model_validate(reading)
        return response_model.model_validate(NOT_A_STATEMENT)
