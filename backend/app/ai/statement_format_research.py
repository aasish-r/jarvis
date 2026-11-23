"""Web research for an issuer's statement-password format (#543).

Implements :class:`~app.domains.finance.capture.unlock_contract.FormatResearcher`:
one web-search model call that finds how an issuer builds the password of its
locked statements, parsed into audited token recipes.

The request carries only the issuer's display name and the document kind. Never a
user id, a private fact or a filename. A failure or timeout returns ``[]``.
"""

import asyncio
import json
import logging
import re

from app.ai.llm import WebSearchClient, describe_parse_error
from app.domains.finance.capture import recipes
from app.domains.finance.capture.unlock_contract import (
    MAX_RESEARCHED_TOKENS,
    ResearchedRecipe,
)

logger = logging.getLogger(__name__)

MAX_RECIPES = 5
ISSUER_MAX_CHARS = 80
QUOTE_MAX_CHARS = 300
URL_MAX_CHARS = 500
RESEARCH_TIMEOUT_SECONDS = 120.0

_KIND_LABELS = {
    "card": "credit card statement",
    "loan": "loan statement",
    "cas": "consolidated account statement (CAS)",
}
_SYSTEM_PROMPT = (
    "You find how an Indian financial institution builds the password that protects "
    "its emailed PDF statements. Search the web and rely only on the institution's own "
    "pages or its help text. Never guess."
)
# The typed password is no format a web page can state.
_RESEARCHABLE = frozenset(recipes.TOKENS) - {"STATEMENT_PASSWORD"}
_URL_RE = re.compile(r"^https?://[^\s]+$", re.IGNORECASE)
_FENCE_RE = re.compile(r"```(?:json)?\s*\n?(.*?)\n?\s*```", re.DOTALL)


def _clean_issuer(issuer: str) -> str:
    return re.sub(r"\s+", " ", issuer).strip()[:ISSUER_MAX_CHARS]


def build_prompt(issuer: str, kind: str) -> str:
    """The whole request: the issuer's display name and the document kind, nothing else."""
    token_lines = "\n".join(
        f"- {name}: {token.label}"
        for name, token in recipes.TOKENS.items()
        if name in _RESEARCHABLE
    )
    return (
        f"Institution: {_clean_issuer(issuer)}\n"
        f"Document: {_KIND_LABELS.get(kind, kind)}\n\n"
        "What is the password format of this document's PDF? Express each format you "
        f"find as an ordered list of at most {MAX_RESEARCHED_TOKENS} of these tokens "
        "(use the names exactly):\n"
        f"{token_lines}\n\n"
        f"Return only JSON: a list of at most {MAX_RECIPES} objects "
        '{"tokens": [token names in order], "source_url": "the page you read", '
        '"quote": "the sentence on that page that states the format"}. '
        "Return [] when you find no format stated by the institution."
    )


def _audit(raw: object) -> list[ResearchedRecipe]:
    """Keep only recipes of known tokens, at most 4 long, with a source URL."""
    if isinstance(raw, dict):
        raw = raw.get("recipes")
    if not isinstance(raw, list):
        return []
    found: list[ResearchedRecipe] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        tokens = item.get("tokens")
        url = item.get("source_url")
        quote = item.get("quote")
        if not isinstance(tokens, list) or not 0 < len(tokens) <= MAX_RESEARCHED_TOKENS:
            continue
        if not all(isinstance(t, str) and t in _RESEARCHABLE for t in tokens):
            continue
        if not isinstance(url, str) or not _URL_RE.match(url.strip()):
            continue
        url = url.strip()
        if len(url) > URL_MAX_CHARS:
            continue
        found.append(
            ResearchedRecipe(
                tokens=tuple(tokens),
                source_url=url,
                quote=quote.strip()[:QUOTE_MAX_CHARS] if isinstance(quote, str) else "",
            )
        )
        if len(found) == MAX_RECIPES:
            break
    return found


def parse_recipes(text: str) -> list[ResearchedRecipe]:
    """Audited recipes from the model's reply; ``[]`` when it is not usable JSON."""
    match = _FENCE_RE.search(text)
    body = match.group(1) if match else text
    start, end = body.find("["), body.rfind("]")
    if start == -1 or end <= start:
        return []
    try:
        return _audit(json.loads(body[start : end + 1]))
    except json.JSONDecodeError:
        return []


class WebFormatResearcher:
    """The production ``FormatResearcher``: one web-search call through ``LLMClient``."""

    def __init__(self, llm: WebSearchClient):
        self._llm = llm

    async def research(self, issuer: str, kind: str) -> list[ResearchedRecipe]:
        if not _clean_issuer(issuer):
            return []
        try:
            text = await asyncio.wait_for(
                self._llm.complete_with_web_search(
                    build_prompt(issuer, kind), system_prompt=_SYSTEM_PROMPT
                ),
                timeout=RESEARCH_TIMEOUT_SECONDS,
            )
            return parse_recipes(text or "")
        except Exception as exc:  # never raises into capture
            logger.warning("statement format research failed error=%s", describe_parse_error(exc))
            return []
