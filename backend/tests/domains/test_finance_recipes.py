"""Password recipes (#543 T2): the seed matches today's patterns, build/match behave.

SYNTHETIC identities only.
"""

from __future__ import annotations

from datetime import date

import pytest

from app.domains.finance.capture import recipes as r
from app.domains.finance.capture import statement_patterns as sp

DOB = date(1990, 5, 7)
PAN = "ABCDE1234F"  # synthetic  # pragma: allowlist secret
MOBILE = "9876543210"  # synthetic


def _identity(**over) -> sp.Identity:
    base = {
        "first_name": "Pemberly",
        "last_name": "Nightjar",
        "date_of_birth": DOB,
        "pan": PAN,
        "card_last4s": ("1234", "5678"),
        "mobile": MOBILE,
    }
    base.update(over)
    return sp.Identity(**base)


def _facts(identity: sp.Identity) -> r.Facts:
    facts = r.Facts()
    for name in ("first_name", "last_name", "date_of_birth", "pan", "mobile"):
        value = getattr(identity, name)
        if value:
            facts[name] = value
    if identity.card_last4s:
        facts["card_last4"] = identity.card_last4s
    return facts


IDENTITIES = [
    _identity(),
    _identity(first_name="Al", last_name="Wu"),  # name topped up by last
    _identity(first_name="Al", last_name="Wu Li"),
    _identity(first_name="Al", last_name=None),  # too short
    _identity(first_name=None),
    _identity(date_of_birth=None),
    _identity(pan=None),
    _identity(mobile=None),
    _identity(mobile="12345"),
    _identity(card_last4s=()),
]
ACCOUNTS = [None, "4LAS0000234760", "XXXX1234", "1234", "AB-12 34/5678", "XXXXXXXX123456"]


def test_seed_ids_and_order_match_statement_patterns() -> None:
    assert [x.id for t in r.CARD_SEED.values() for x in t] == [
        p.id for t in sp.PATTERNS.values() for p in t
    ]
    assert list(r.CARD_SEED) == list(sp.PATTERNS)
    assert list(r.LENDER_SEED) == list(sp.LENDER_PATTERNS)
    for lender, table in sp.LENDER_PATTERNS.items():
        assert [x.id for x in r.LENDER_SEED[lender]] == [p.id for p in table]
    assert [x.id for x in r.FALLBACK_SEED] == [p.id for p in sp.FALLBACK_PATTERNS]
    assert len({x.id for x in r.SEED}) == len(r.SEED)
    assert {x.id for x in r.SEED} == sp.known_pattern_ids()


def test_seed_only_uses_known_tokens() -> None:
    for recipe in r.SEED:
        assert all(t in r.TOKENS for t in recipe.tokens)


@pytest.mark.parametrize("identity", IDENTITIES)
def test_card_seed_builds_the_same_passwords(identity: sp.Identity) -> None:
    facts = _facts(identity)
    for issuer in sp.PATTERNS:
        for old, new in zip(sp.PATTERNS[issuer], r.seed_for_issuer(issuer), strict=True):
            for last4 in ("1234", "5678"):
                expected = old.build(identity, last4)
                got = r.build(new, facts, r.Context(card_last4=last4))
                assert (got if isinstance(got, str) else None) == expected, new.id
    # the same set of passwords as `candidates`, in order, with each card's last 4
    for issuer in sp.PATTERNS:
        want = [pw for _id, pw in sp.candidates(issuer, identity, last4s=identity.card_last4s)]
        got_all: list[str] = []
        for recipe in r.seed_for_issuer(issuer):
            built = r.build_all(recipe, facts, r.Context())
            for pw in [] if isinstance(built, r.Missing) else built:
                if pw not in got_all:
                    got_all.append(pw)
        assert got_all == want


@pytest.mark.parametrize("identity", IDENTITIES)
@pytest.mark.parametrize("account", ACCOUNTS)
@pytest.mark.parametrize("lender", [None, *sp.LENDER_PATTERNS])
def test_loan_seed_builds_the_same_passwords(
    identity: sp.Identity, account: str | None, lender: str | None
) -> None:
    facts, ctx = _facts(identity), r.Context(loan_account=account)
    old_table = [*sp.LENDER_PATTERNS.get(lender or "", ()), *sp.FALLBACK_PATTERNS]
    new_table = r.seed_for_lender(lender)
    assert [p.id for p in old_table] == [x.id for x in new_table]
    parsed = sp.normalise_account(account)
    for old, new in zip(old_table, new_table, strict=True):
        got = r.build(new, facts, ctx)
        # PAN: a malformed PAN is built here, refused there; fixtures use a valid one
        assert (got if isinstance(got, str) else None) == old.build(identity, parsed), new.id


def test_build_reports_exactly_the_missing_fields() -> None:
    recipe = r.seed_recipe("hdfc_name4_ddmm_upper")
    assert recipe
    assert r.build(recipe, r.Facts(), r.Context()) == r.Missing(("first_name", "date_of_birth"))
    assert r.build(recipe, r.Facts(first_name="Pemberly"), r.Context()) == r.Missing(
        ("date_of_birth",)
    )
    assert r.build(recipe, r.Facts(first_name="Pemberly", date_of_birth=DOB), r.Context()) == (
        "PEMB0705"
    )
    # a short first name needs the last name
    short = r.Facts(first_name="Al", date_of_birth=DOB)
    assert r.build(recipe, short, r.Context()) == r.Missing(("last_name",))
    card = r.seed_recipe("icici_name4_card4_lower")
    assert card
    assert r.build(card, r.Facts(first_name="Pemberly"), r.Context()) == r.Missing(("card_last4",))
    assert r.build(card, r.Facts(first_name="Pemberly"), r.Context(card_last4="1234")) == (
        "pemb1234"
    )


def test_context_gaps_are_missing_with_no_private_field() -> None:
    recipe = r.seed_recipe("loan_account_last4")
    assert recipe
    assert r.build(recipe, r.Facts(), r.Context()) == r.Missing(())
    assert r.build(recipe, r.Facts(), r.Context(loan_account="XXXX9876")) == "9876"
    full = r.seed_recipe("loan_account")
    assert full
    assert r.build(full, r.Facts(), r.Context(loan_account="XXXX9876")) == r.Missing(())


def test_customer_id_and_statement_password_tokens() -> None:
    assert r.build(
        r.Recipe("x", ("CUSTOMER_ID",)), r.Facts(customer_id="12345678"), r.Context()
    ) == ("12345678")
    sp_recipe = r.Recipe("y", ("STATEMENT_PASSWORD",))
    assert r.build(sp_recipe, r.Facts(), r.Context()) == r.Missing(("statement_password",))
    assert r.TOKENS["STATEMENT_PASSWORD"].field == "statement_password"
    assert {t.field for t in r.TOKENS.values() if t.field} <= set(r.FIELDS)
    assert r.TOKENS["CARD_LAST4"].scope == "card account id"
    assert r.TOKENS["CUSTOMER_ID"].scope == "institution name"


def test_label_is_plain_english() -> None:
    recipe = r.seed_recipe("hdfc_name4_ddmm_upper")
    assert recipe
    assert r.label(recipe) == (
        "first 4 letters of your first name in capitals + day and month of birth"
    )


def test_unknown_token_is_a_value_error() -> None:
    with pytest.raises(ValueError, match="unknown recipe token"):
        r.build(r.Recipe("z", ("NOPE",)), r.Facts(), r.Context())


FACTS = r.Facts(
    first_name="Pemberly", last_name="Nightjar", date_of_birth=DOB, pan=PAN, mobile=MOBILE
)


def test_match_finds_a_learned_recipe() -> None:
    got = r.match_password("PEMB0705", FACTS, r.Context())
    assert isinstance(got, r.Learned)
    assert got.recipe.tokens == ("NAME4_UPPER", "DDMM")
    assert got.recipe.id == "learned_name4_upper_ddmm"
    got = r.match_password("pemb07051990", FACTS, r.Context())
    assert isinstance(got, r.Learned)
    assert got.recipe.tokens == ("NAME4_LOWER", "DDMMYYYY")
    got = r.match_password("abcde1234f", FACTS, r.Context())
    assert isinstance(got, r.Learned) and got.recipe.tokens == ("PAN_LOWER",)
    got = r.match_password("07/05/1990", FACTS, r.Context())
    assert isinstance(got, r.Learned) and got.recipe.tokens == ("DD/MM/YYYY",)


def test_match_uses_context_and_card_last4s() -> None:
    facts = r.Facts(first_name="Pemberly", card_last4=("1234", "5678"))
    got = r.match_password("PEMB5678", facts, r.Context())
    assert isinstance(got, r.Learned) and got.recipe.tokens == ("NAME4_UPPER", "CARD_LAST4")
    got = r.match_password("PEMB9999", facts, r.Context(card_last4="9999"))
    assert isinstance(got, r.Learned) and got.recipe.tokens == ("NAME4_UPPER", "CARD_LAST4")
    got = r.match_password(
        "4LAS0000234760"[-6:], r.Facts(), r.Context(loan_account="4LAS0000234760")
    )
    assert isinstance(got, r.Learned) and got.recipe.tokens == ("ACCOUNT_LAST6",)


def test_match_prefers_tried_recipe_id_and_up_to_three_tokens() -> None:
    tried = r.seed_recipe("hdfc_name4_ddmm_upper")
    assert tried
    got = r.match_password("PEMB0705", FACTS, r.Context(), tried=[tried])
    assert got == r.Learned(tried)
    got = r.match_password("PEMB" + "0705" + PAN, FACTS, r.Context())
    assert isinstance(got, r.Learned)
    assert got.recipe.tokens == ("NAME4_UPPER", "DDMM", "PAN_UPPER")
    # four tokens is out of reach
    assert r.match_password("PEMB" + "0705" + "3210" + PAN, FACTS, r.Context()) is None


def test_match_never_learns_the_typed_password_itself() -> None:
    facts = r.Facts(statement_password="hunter22")
    assert r.match_password("hunter22", facts, r.Context()) is None


def test_near_miss_on_one_differing_field() -> None:
    tried = r.seed_recipe("hdfc_name4_ddmm_upper")
    assert tried
    got = r.match_password("PEMB0805", FACTS, r.Context(), tried=[tried])
    assert isinstance(got, r.NearMiss)
    assert got.recipe == tried
    assert got.field == "date_of_birth"
    assert got.corrected_value == date(1990, 5, 8)
    # the full DOB shape, one differing part
    tried = r.seed_recipe("hdfc_dob_ddmmyyyy")
    assert tried
    got = r.match_password("07051991", FACTS, r.Context(), tried=[tried])
    assert isinstance(got, r.NearMiss) and got.corrected_value == date(1991, 5, 7)
    # PAN
    tried = r.seed_recipe("hdfc_pan_upper")
    assert tried
    got = r.match_password("ABCDE1234G", FACTS, r.Context(), tried=[tried])
    assert isinstance(got, r.NearMiss) and (got.field, got.corrected_value) == ("pan", "ABCDE1234G")


def test_no_near_miss_when_shape_or_two_parts_differ() -> None:
    tried = r.seed_recipe("hdfc_name4_ddmm_upper")
    assert tried
    assert r.match_password("PEMB080", FACTS, r.Context(), tried=[tried]) is None  # length
    assert r.match_password("PEMX0805", FACTS, r.Context(), tried=[tried]) is None  # two parts
    assert r.match_password("PEMB3202", FACTS, r.Context(), tried=[tried]) is None  # no such date
    assert (
        r.match_password("PEMB0805", r.Facts(first_name="Pemberly"), r.Context(), [tried]) is None
    )
    assert r.match_password("", FACTS, r.Context(), tried=[tried]) is None


def test_nothing_private_shows_in_repr_or_errors() -> None:
    secret_facts = r.Facts(first_name="Zebulon", pan=PAN, date_of_birth=DOB)
    text = repr(secret_facts) + str(secret_facts) + repr(r.Context("4321", "SECRET99"))
    assert (
        "Zebulon" not in text and PAN not in text and "4321" not in text and "SECRET99" not in text
    )
    miss = r.NearMiss(r.Recipe("x", ("DDMM",)), "date_of_birth", date(1990, 5, 8))
    assert "1990" not in repr(miss) and "1990" not in str(miss)
    with pytest.raises(ValueError) as err:
        r.build(r.Recipe("z", ("NOPE",)), secret_facts, r.Context())
    assert "Zebulon" not in str(err.value)


def test_a_tried_recipe_with_an_unknown_token_is_skipped_not_an_error() -> None:
    researched = r.Recipe("research_x", ("NAME4_UPPER", "DOB_MMDD"))
    tried = r.seed_recipe("hdfc_name4_ddmm_upper")
    assert tried
    assert r.match_password("PEMB0705", FACTS, r.Context(), tried=[researched, tried]) == (
        r.Learned(tried)
    )
    assert r.match_password("zzzz", FACTS, r.Context(), tried=[researched]) is None


def test_no_near_miss_for_a_fact_stored_per_card_or_institution() -> None:
    tried = r.seed_recipe("hdfc_name4_card4_upper")
    assert tried
    facts = r.Facts({**FACTS, "card_last4": ("1111", "2222")})
    assert r.match_password("PEMB3333", facts, r.Context(), tried=[tried]) is None
