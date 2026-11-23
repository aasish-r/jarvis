import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from app.ai import statement_format_research as research_module
from app.ai.llm import WEB_SEARCH_TIMEOUT_SECONDS, LiteLLMClient, WebSearchClient
from app.ai.statement_format_research import WebFormatResearcher
from app.domains.finance.capture.unlock_contract import FormatResearcher, ResearchedRecipe


class FakeLLM:
    def __init__(self, reply: str | Exception | None = None):
        self.reply = reply
        self.calls: list[tuple[str, str | None]] = []

    async def complete_with_web_search(self, prompt: str, system_prompt: str | None = None) -> str:
        self.calls.append((prompt, system_prompt))
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply or "[]"


def _item(tokens, url="https://www.example-bank.in/help", quote="Password is ..."):
    return {"tokens": tokens, "source_url": url, "quote": quote}


async def _research(reply, issuer="Example Bank", kind="card"):
    return await WebFormatResearcher(FakeLLM(reply)).research(issuer, kind)


def test_satisfies_the_contract_protocols():
    assert isinstance(FakeLLM(), WebSearchClient)
    assert isinstance(LiteLLMClient("anthropic/claude-haiku-5-5"), WebSearchClient)
    researcher: FormatResearcher = WebFormatResearcher(FakeLLM())
    assert researcher


async def test_valid_recipe_is_returned_with_source_and_quote():
    reply = json.dumps([_item(["NAME4_UPPER", "DDMM"], quote="First 4 letters of name + DDMM")])
    assert await _research(reply) == [
        ResearchedRecipe(
            tokens=("NAME4_UPPER", "DDMM"),
            source_url="https://www.example-bank.in/help",
            quote="First 4 letters of name + DDMM",
        )
    ]


async def test_reply_in_a_fence_with_prose_is_parsed():
    reply = "Found it:\n```json\n" + json.dumps([_item(["PAN_UPPER"])]) + "\n```"
    assert [r.tokens for r in await _research(reply)] == [("PAN_UPPER",)]


async def test_audit_drops_unknown_tokens_missing_urls_and_long_recipes():
    reply = json.dumps(
        [
            _item(["NAME4_UPPER", "BIRTH_SIGN"]),  # unknown token
            _item(["DDMM"], url=""),  # no source
            _item(["DDMM"], url="not a url"),
            {"tokens": ["DDMM"], "quote": "x"},  # no source key
            _item(["NAME4_UPPER", "DDMM", "YYYY", "MOBILE_LAST4", "CARD_LAST4"]),  # 5 tokens
            _item([]),
            _item(["STATEMENT_PASSWORD"]),  # the typed password is no stated format
            "garbage",
            _item(["NAME4_LOWER", "DDMM", "YYYY", "CARD_LAST4"]),  # 4 tokens: kept
        ]
    )
    assert [r.tokens for r in await _research(reply)] == [
        ("NAME4_LOWER", "DDMM", "YYYY", "CARD_LAST4")
    ]


async def test_at_most_five_recipes():
    reply = json.dumps([_item(["DDMM"], url=f"https://e.in/{i}") for i in range(9)])
    assert len(await _research(reply)) == 5


@pytest.mark.parametrize("reply", ["", "no format found", "[", "{}", '{"a": 1}', "null"])
async def test_unusable_replies_give_nothing(reply):
    assert await _research(reply) == []


async def test_llm_failure_returns_empty_and_never_raises():
    assert await _research(RuntimeError("boom")) == []


async def test_timeout_returns_empty(monkeypatch):
    class Slow:
        async def complete_with_web_search(self, prompt, system_prompt=None):
            await asyncio.sleep(10)

    monkeypatch.setattr(research_module, "RESEARCH_TIMEOUT_SECONDS", 0.01)
    assert await WebFormatResearcher(Slow()).research("Example Bank", "card") == []


async def test_request_carries_only_issuer_and_document_kind():
    llm = FakeLLM("[]")
    await WebFormatResearcher(llm).research("  Example\nBank  ", "loan")
    [(prompt, system)] = llm.calls
    assert "Institution: Example Bank\n" in prompt
    assert "Document: loan statement\n" in prompt
    # Everything else is the fixed instruction and the token vocabulary.
    fixed = research_module.build_prompt("X", "loan").replace("Institution: X", "")
    assert prompt.replace("Institution: Example Bank", "") == fixed
    for secret in ("user", "@", ".pdf", "dob", "pan:"):
        assert secret not in (prompt + (system or "")).lower().replace("pan_", "")


async def test_blank_issuer_makes_no_call():
    llm = FakeLLM("[]")
    assert await WebFormatResearcher(llm).research("   ", "card") == []
    assert llm.calls == []


# --- LiteLLMClient.complete_with_web_search ---------------------------------


def _completion(text: str):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=text, tool_calls=None))]
    )


async def test_anthropic_client_sends_the_server_side_web_search_tool():
    client = LiteLLMClient("anthropic/claude-haiku-5-5", api_key="k")
    with patch("app.ai.llm.acompletion", AsyncMock(return_value=_completion("hi"))) as mock:
        assert await client.complete_with_web_search("p", system_prompt="s") == "hi"
    kwargs = mock.call_args.kwargs
    assert kwargs["tools"][0]["type"].startswith("web_search")
    assert kwargs["tools"][0]["name"] == "web_search"
    assert kwargs["timeout"] == WEB_SEARCH_TIMEOUT_SECONDS
    assert [m["role"] for m in kwargs["messages"]] == ["system", "user"]


async def test_other_providers_use_web_search_options():
    client = LiteLLMClient("openai/gpt-4o-search-preview")
    with patch("app.ai.llm.acompletion", AsyncMock(return_value=_completion("x"))) as mock:
        await client.complete_with_web_search("p")
    kwargs = mock.call_args.kwargs
    assert "tools" not in kwargs
    assert "web_search_options" in kwargs
