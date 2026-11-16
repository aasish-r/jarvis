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
    assert set(groups) == {"banks_cards", "merchants", "investments"}
    for sender in ("utkarshbank.com", "indiapost.gov.in", "swiggy", "zepto", "zerodha", "nsdl"):
        assert any(sender in group for group in groups.values())
    terms = gmail_query.sender_terms()
    assert len(terms) == len(set(terms))


def test_query_is_bounded():
    query = gmail_query.build_query(date(2026, 1, 1))
    assert len(query) < gmail_query.MAX_QUERY_CHARS
    assert "\n" not in query
