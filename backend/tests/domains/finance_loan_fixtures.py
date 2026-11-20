"""Synthetic lender loan reports and the model's recorded readings (#541, ADR-0057).

SYNTHETIC: every report below is invented for tests. The layouts follow how text
extraction reads a loan-against-securities holding statement, a bank home-loan
statement and a vehicle-loan statement, but every name, number and amount is
fictional. Each text has a recorded :class:`LoanReading` the way the model would
return it; tests feed those through a fake LLM client so grounding, not the model,
is what is under test.
"""

from __future__ import annotations

from app.domains.finance.capture.loan_reader import LoanReading

# Private details printed in the LAS report; the prompt must never carry them.
LAS_PAN = "ABCDE1234F"  # synthetic  # pragma: allowlist secret
LAS_PHONE = "9876543210"  # synthetic  # pragma: allowlist secret
LAS_EMAIL = "pemberly@example.com"

# --- A loan against securities (Bajaj-style holding statement) ------------------------

LAS_ACCOUNT = "4LAS0000234760"
LAS_TEXT = """\
Bajaj Finance Limited
SYNTHETIC SAMPLE - NOT A REAL REPORT
Loan Against Securities - Holding Statement
Customer Name: Pemberly Nightjar
PAN: ABCDE1234F
Registered Email: pemberly@example.com  Mobile: 9876543210
Loan Account Number: 4LAS0000234760
Statement as on: 14/11/2026
Sanctioned Limit (Rs.)            10,00,000.00
Loan Amount (Rs.)                  4,60,000.00
Drawing Power (Rs.)                4,65,099.00
Available for Disbursement (Rs.)       5,099.00
DP to Loan (%)                          101.98
Shortfall (Rs.)                            0.00
Interest Outstanding (Rs.)             3,412.50
Rate of Interest                    10.75% p.a.
Scrip Name            Quantity   Closing Price   Value (Rs.)   Haircut   Eligible Value (Rs.)
NORTHWIND INDUSTRIES      120        2,105.40      2,52,648.00   50%     1,26,324.00
LAKESIDE POWER LTD        800          512.25      4,09,800.00   50%     2,04,900.00
EMBERLY TECHNOLOGIES      150        1,782.50      2,67,375.00   50%     1,33,875.00
Total                                             9,29,823.00           4,65,099.00
"""
LAS_READING = LoanReading(
    is_loan_report=True,
    lender_name="Bajaj Finance Limited",
    loan_kind="securities",
    account_ref="4LAS0000234760",
    as_of="2026-11-14",
    sanction="10,00,000.00",
    outstanding="4,60,000.00",
    outstanding_interest="3,412.50",
    drawing_power="4,65,099.00",
    available_to_draw="5,099.00",
    shortfall="0.00",
    collateral_value="9,29,823.00",
    coverage_percent="101.98",
    interest_rate_percent="10.75",
    other_figures=[
        {"label": "Margin call", "value": "25,000.00"},  # not in the text: dropped
        {"label": "Eligible value", "value": "4,65,099.00"},
    ],
)

# --- A bank home loan statement --------------------------------------------------------

HOME_ACCOUNT = "671234588"
HOME_TEXT = """\
HDFC Bank Limited
SYNTHETIC SAMPLE - NOT A REAL STATEMENT
Home Loan Account Statement
Borrower: Quintessa Marlowe
Loan Account No: 671234588
Statement Date: 01/11/2026
Loan Amount Disbursed      Rs. 45,00,000.00
Principal Outstanding      Rs. 38,72,415.62
EMI Amount                 Rs. 41,256.00
Rate of Interest           8.65 %
Next EMI Due Date          05/12/2026
Balance Tenure             196 months
"""
HOME_READING = LoanReading(
    is_loan_report=True,
    lender_name="HDFC Bank Limited",
    loan_kind="home",
    account_ref="671234588",
    as_of="2026-11-01",
    sanction="45,00,000.00",
    outstanding="38,72,415.62",
    emi="41,256.00",
    interest_rate_percent="8.65",
    next_due_on="2026-12-05",
    other_figures=[{"label": "Balance tenure", "value": "196 months"}],
)

# --- A vehicle loan statement from a lender --------------------------------------------

VEHICLE_ACCOUNT = "TCVL-0099-8812"
VEHICLE_TEXT = """\
Tata Capital Limited
SYNTHETIC SAMPLE - NOT A REAL STATEMENT
Vehicle Loan Statement of Account
Customer: Ozymandias Fernhollow
Agreement No: TCVL-0099-8812
Statement Period: 01/10/2026 to 31/10/2026
Outstanding Principal          Rs. 3,18,904.00
EMI                            Rs. 14,870.00
Overdue Charges                Rs. 590.00
Overdue EMIs                   1
"""
VEHICLE_READING = LoanReading(
    is_loan_report=True,
    lender_name="Tata Capital Limited",
    loan_kind="vehicle",
    account_ref="TCVL-0099-8812",
    as_of="2026-10-31",
    outstanding="3,18,904.00",
    emi="14,870.00",
    outstanding_charges="590.00",
)

NOT_A_REPORT = LoanReading(is_loan_report=False)
