"""The statement-unlock contract (#543): what a locked statement waits on, the bell
item's data, the two answer endpoints and the format researcher.

Shapes only; no I/O. Wave 1 builds on these names exactly:

- :data:`WaitingOn` is stored in the nullable ``waiting_on`` JSON column of
  ``finance_card_statements``, ``finance_loan_reports`` and
  ``finance_cas_statements`` (``WaitingOnFact`` or ``WaitingOnPassword``,
  discriminated by ``need``). Parse a stored value with :func:`parse_waiting_on`.
- :data:`StatementUnlockData` is a ``statement_unlock`` bell item's
  ``parsed_data``: one item per missing fact keyed ``field:scope``, one per locked
  account (or CAS scope) for ``need: password``.
- ``POST /api/finance/unlock/fact`` takes :class:`UnlockFactRequest` and returns
  :class:`UnlockFactResponse`; ``POST /api/finance/unlock/password`` takes
  :class:`UnlockPasswordRequest` and returns :class:`UnlockPasswordResponse`.
- :class:`FormatResearcher` is the web-research seam the resolver calls on a miss.

**No shape here ever holds a private-fact value or a password**, except the two
request bodies, whose ``value`` / ``password`` are excluded from ``repr`` and from
validation errors. A recipe is a list of token names, never a password.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from app.domains.memory.schemas import PrivateField

STATEMENT_UNLOCK_TYPE = "statement_unlock"

StatementKind = Literal["card", "loan", "cas"]
# The private ``statement_password`` scope of a CAS (and a WaitingOn's ``cas_scope``).
CasScope = Literal["cas:depository", "cas:rta"]
# A fact the bell may ask for: every private field but the password, which has its own answer.
FactField = Literal[
    "first_name",
    "last_name",
    "date_of_birth",
    "pan",
    "mobile",
    "card_last4",
    "customer_id",
]

MAX_RESEARCHED_TOKENS = (
    4  # longest researched recipe kept; recipes.MAX_TOKENS bounds learning by search
)
VALUE_MAX = 128


# --- What a locked statement waits on ----------------------------------------


class TriedFormat(BaseModel):
    """One format the resolver built and tried, for the bell's explanation (AC13)."""

    format_id: str
    # Plain English, from ``recipes.label`` ("first 4 letters of your name + DDMM").
    label: str
    source_url: str | None = None
    # The private fields the recipe used (named only, never their values).
    fields_used: list[PrivateField] = Field(default_factory=list)
    model_config = ConfigDict(extra="forbid")


class WaitingOnFact(BaseModel):
    """A buildable format needs one fact the owner has not saved."""

    need: Literal["fact"] = "fact"
    field: FactField
    scope: str | None = None
    model_config = ConfigDict(extra="forbid")


class WaitingOnPassword(BaseModel):
    """Every known and researched format failed with all its facts known: ask for the password.

    Exactly one of ``account_id`` (a card or loan account) and ``cas_scope``.
    """

    need: Literal["password"] = "password"
    account_id: str | None = None
    cas_scope: CasScope | None = None
    tried: list[TriedFormat] = Field(default_factory=list)
    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def _one_target(self) -> WaitingOnPassword:
        if (self.account_id is None) == (self.cas_scope is None):
            raise ValueError("exactly one of account_id and cas_scope is required")
        return self


WaitingOn = Annotated[WaitingOnFact | WaitingOnPassword, Field(discriminator="need")]
_WAITING_ON = TypeAdapter(WaitingOn)


def parse_waiting_on(value: dict | None) -> WaitingOnFact | WaitingOnPassword | None:
    """A stored ``waiting_on`` column value as its model; ``None`` when unset or unreadable."""
    if not value:
        return None
    try:
        return _WAITING_ON.validate_python(value)
    except ValueError:
        return None


def dump_waiting_on(value: WaitingOnFact | WaitingOnPassword | None) -> dict | None:
    """The JSON to store in a ``waiting_on`` column."""
    return value.model_dump(mode="json") if value is not None else None


def fact_key(field: str, scope: str | None) -> str:
    """The bell key of a missing fact: ``field:scope`` (``field:`` when unscoped)."""
    return f"{field}:{scope or ''}"


# --- The statement_unlock bell item ------------------------------------------


class WaitingStatement(BaseModel):
    """One statement an item stands for, named for the owner. No figures, no value."""

    kind: StatementKind
    statement_id: str
    account_id: str | None = None
    # "SBI Card statement", "Bajaj Finserv loan statement", "NSDL CAS".
    name: str
    model_config = ConfigDict(extra="forbid")


class StatementUnlockFactData(BaseModel):
    """``parsed_data`` of a ``need: fact`` item: one per missing ``field:scope``."""

    need: Literal["fact"] = "fact"
    key: str  # fact_key(field, scope)
    field: FactField
    scope: str | None = None
    # Non-secret label of the fact ("Your date of birth", "HDFC Regalia card's last 4").
    label: str
    statements: list[WaitingStatement] = Field(default_factory=list)
    # True after a saved answer was tried and no statement opened (AC7).
    still_locked: bool = False
    resolved_by: str | None = None
    model_config = ConfigDict(extra="forbid")


class StatementUnlockPasswordData(BaseModel):
    """``parsed_data`` of a ``need: password`` item: one per locked account or CAS scope."""

    need: Literal["password"] = "password"
    key: str  # the account id, or the CAS scope
    account_id: str | None = None
    cas_scope: CasScope | None = None
    kind: StatementKind
    account_name: str
    issuer: str  # display only
    # The account's institution ("HDFC Bank"): the scope a customer ID is saved under.
    institution: str | None = None
    status: Literal["needs_password", "wrong_password"] = "needs_password"
    tried: list[TriedFormat] = Field(default_factory=list)
    statements: list[WaitingStatement] = Field(default_factory=list)
    resolved_by: str | None = None
    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def _one_target(self) -> StatementUnlockPasswordData:
        if (self.account_id is None) == (self.cas_scope is None):
            raise ValueError("exactly one of account_id and cas_scope is required")
        return self


StatementUnlockData = Annotated[
    StatementUnlockFactData | StatementUnlockPasswordData, Field(discriminator="need")
]
STATEMENT_UNLOCK_DATA = TypeAdapter(StatementUnlockData)


# --- The two answers ----------------------------------------------------------


class UnlockFactRequest(BaseModel):
    """``POST /api/finance/unlock/fact``: save one missing private fact."""

    field: FactField
    scope: str | None = Field(default=None, max_length=80)
    value: str = Field(min_length=1, max_length=VALUE_MAX, repr=False)
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class UnlockFactResponse(BaseModel):
    opened: int
    still_waiting: int


class UnlockPasswordRequest(BaseModel):
    """``POST /api/finance/unlock/password``: the last-resort password for one account or CAS."""

    account_id: str | None = None
    cas_scope: CasScope | None = None
    password: str = Field(min_length=1, max_length=VALUE_MAX, repr=False)
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    @model_validator(mode="after")
    def _one_target(self) -> UnlockPasswordRequest:
        if (self.account_id is None) == (self.cas_scope is None):
            raise ValueError("exactly one of account_id and cas_scope is required")
        return self


class LearnedFormat(BaseModel):
    """The recipe a typed password taught for the issuer (AC9, AC16)."""

    label: str


class CorrectedFact(BaseModel):
    """A private fact a typed password corrected (AC15).

    ``memory_id`` is the replaced (now forgotten) row: restoring it through the
    memory restore path is the Undo. ``label`` is the fact's non-secret label.
    """

    memory_id: str
    field: FactField
    label: str


class UnlockPasswordResponse(BaseModel):
    opened: int
    learned_format: LearnedFormat | None = None
    corrected_fact: CorrectedFact | None = None


# --- Showing a tried format (#547) -------------------------------------------


class TriedRevealRequest(BaseModel):
    """``POST /api/finance/unlock/reveal``: the password one tried format builds now.

    Exactly one of ``account_id`` and ``cas_scope`` names the bell item's target, as
    in :class:`UnlockPasswordRequest`; ``format_id`` is one of its ``tried`` entries.
    """

    account_id: str | None = None
    cas_scope: CasScope | None = None
    format_id: str = Field(min_length=1, max_length=120)
    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def _one_target(self) -> TriedRevealRequest:
        if (self.account_id is None) == (self.cas_scope is None):
            raise ValueError("exactly one of account_id and cas_scope is required")
        return self


class TriedRevealResponse(BaseModel):
    """The built password, or the private facts it can no longer be built without.

    Built on request from the owner's current facts and the format's recipe; nothing
    is stored. ``value`` is ``None`` exactly when ``missing`` names a field. The route
    answers ``Cache-Control: no-store``, and ``repr`` hides the value.
    """

    value: str | None = Field(default=None, repr=False)
    missing: list[PrivateField] = Field(default_factory=list)


# --- Web research -------------------------------------------------------------


@dataclass(frozen=True)
class ResearchedRecipe:
    """One password format a web lookup found: token names, where, and the sentence."""

    tokens: tuple[str, ...]
    source_url: str
    quote: str


class FormatResearcher(Protocol):
    """Looks up an issuer's statement password format on the web.

    The request carries only ``issuer`` (a display name) and ``kind``
    (:data:`StatementKind`), never a user id, a fact or a filename. Returns at most a
    few audited recipes; a failure returns ``[]`` and never raises into capture.
    """

    async def research(self, issuer: str, kind: str) -> list[ResearchedRecipe]: ...


__all__ = [
    "MAX_RESEARCHED_TOKENS",
    "STATEMENT_UNLOCK_DATA",
    "STATEMENT_UNLOCK_TYPE",
    "CasScope",
    "CorrectedFact",
    "FactField",
    "FormatResearcher",
    "LearnedFormat",
    "ResearchedRecipe",
    "StatementKind",
    "StatementUnlockData",
    "StatementUnlockFactData",
    "StatementUnlockPasswordData",
    "TriedFormat",
    "UnlockFactRequest",
    "UnlockFactResponse",
    "UnlockPasswordRequest",
    "UnlockPasswordResponse",
    "WaitingOn",
    "WaitingOnFact",
    "WaitingOnPassword",
    "WaitingStatement",
    "dump_waiting_on",
    "fact_key",
    "parse_waiting_on",
]
