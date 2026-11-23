"""The Gmail search Jarvis composes (no label contract, ADR-0055 Addendum #4)."""

from datetime import date

from app.domains.finance.capture import gmail_query


def test_query_is_window_and_sender_or_keyword():
    query = gmail_query.build_query(date(2026, 5, 16))

    assert query.startswith("after:2026/05/16 (from:(")
    assert query.endswith("))")
    # sender branch OR keyword branch, joined by a single top-level OR
    sender_part, keyword_part = query.split(") OR (", 1)
    assert "hdfcbank.net OR hdfcbank.com" in sender_part
    assert '"google payments"' in sender_part
    assert '"coin by zerodha"' in sender_part
    assert "debited" in keyword_part
    assert '"transaction alert"' in keyword_part
    assert '"consolidated account statement"' in keyword_part
    assert "SIP" in keyword_part


def test_allowlist_is_grouped_and_deduplicated_in_the_query():
    groups = gmail_query.SENDER_ALLOWLIST
    assert set(groups) == {"banks_cards", "merchants", "investments", "payments_wallets"}
    for sender in ("utkarshbank.com", "indiapost.gov.in", "swiggy", "zepto", "zerodha", "nsdl"):
        assert any(sender in group for group in groups.values())
    terms = gmail_query.sender_terms()
    assert len(terms) == len(set(terms))


def test_query_is_bounded():
    query = gmail_query.build_query(date(2026, 1, 1))
    assert len(query) < gmail_query.MAX_QUERY_CHARS
    assert "\n" not in query


def test_query_reaches_dot_bank_domains_and_brand_bare_senders():
    senders = " ".join(gmail_query.sender_terms())
    for token in (
        "bank.in", "hdfcbank", "icicibank", "axisbank", "kotak", "sbi", "sbicard",
        "idfcfirstbank", "yesbank", "indusind", "rblbank", "hsbc", "sc.com",
        "bankofbaroda", "pnb", "canarabank", "unionbank", "aubank", "federalbank",
        "utkarsh", "cdslstatement", "paytm", "phonepe", "cred", "mobikwik", "kuvera",
        "paytmmoney", "angelone", "dhan", "protean", "nsdl",
    ):  # fmt: skip
        assert token in senders.split(), token
    assert "statement" in gmail_query.FINANCE_KEYWORDS
    assert len(gmail_query.build_query(date(2026, 1, 1))) < gmail_query.MAX_QUERY_CHARS


def test_extension_query_is_bounded_by_dates_and_reads_bank_senders_only():
    query = gmail_query.build_extension_query(date(2024, 11, 19), date(2026, 5, 20))

    assert query.startswith("after:2024/11/19 before:2026/05/20 from:(")
    assert "hdfcbank.net" in query and "sbicard" in query
    # No keyword branch and no merchant / wallet / investment senders.
    for excluded in ("debited", "statement", "swiggy", "paytm", "zerodha", "OR ("):
        assert excluded not in query, excluded
    assert len(query) < gmail_query.MAX_QUERY_CHARS
    assert gmail_query.before_clause(date(2026, 5, 20)) == "before:2026/05/20"


def test_query_reaches_cashback_reward_and_fee_reversal_mail():
    for keyword in ("cashback", "reward", "annual fee", "membership", "renewal", "subscription"):
        assert keyword in gmail_query.FINANCE_KEYWORDS, keyword
    query = gmail_query.build_query(date(2026, 1, 1))
    assert '"annual fee"' in query and "cashback" in query
    assert len(query) < gmail_query.MAX_QUERY_CHARS


def test_amazon_pay_is_searched_and_its_reread_query_is_bounded():
    assert "amazonpay" in gmail_query.sender_terms()
    assert "amazonpay" in gmail_query.build_query(date(2026, 1, 1))
    query = gmail_query.build_amazon_pay_query(date(2025, 1, 2))
    assert query == "after:2025/01/02 from:(amazonpay)"
    assert len(gmail_query.build_query(date(2026, 1, 1))) < gmail_query.MAX_QUERY_CHARS
