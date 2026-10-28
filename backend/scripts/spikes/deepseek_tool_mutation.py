#!/usr/bin/env python3
"""Real-provider spike: does DeepSeek honour a mid-turn ``tools`` mutation?

ADR-0043's named gate. ``stream_turn`` starts a turn with a small core plus the
``assistant__search_tools`` meta-tool, and after a search it appends the matched
Capability definitions to the *next* model step's ``tools`` array. Scripted-model
tests prove our loop builds that array correctly; they cannot prove the provider
honours it. This script asks the real provider:

1. After a real search result, does the model call the newly appended tool in the
   same turn? (If not, ADR-0043's documented next-turn fallback is required.)
2. What does a changed ``tools`` prefix do to DeepSeek's automatic prompt cache,
   and what does each step cost in tokens and latency?
3. Does a directly requested non-core action still call the tool with no search
   when the full catalog is offered (the no-starvation comparison)?

It is deliberately not a pytest test and not CI: it spends real money and depends
on the provider. Run it from ``backend/``:

    uv run python scripts/spikes/deepseek_tool_mutation.py

The model and key come from ``app.config.settings`` through the same
``get_llm_client()`` factory ``get_assistant_llm()`` uses; the real system prompt,
real core set and real ``ToolDiscovery`` do the work. It reproduces the loop's
step behaviour locally rather than calling ``stream_turn`` because that loop is
DB-bound (conversation, trust spine, persistence) and this spike must not need a
database or write user data. Capability calls that the model emits are *not*
executed; the step after one receives a clearly marked synthetic tool result so
the model can finish its answer.

The one deviation from ``LiteLLMClient.stream_chat`` is
``stream_options={"include_usage": True}``, added because that method discards
usage; without it there are no token/cache numbers to record. The rest of the
request (model, key, messages, ``tools``, ``tool_choice``, ``timeout``, streaming
and fragment assembly) mirrors ``app/ai/llm.py``'s ``stream_chat`` exactly.

No secrets are printed. Transient provider errors are retried once, then the run
exits non-zero. A *negative* verdict (the provider ignores the mutation, or the
model never searches) still exits 0: the run succeeded, the answer is no.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from importlib.metadata import version as package_version
from typing import Any

import litellm
from litellm import acompletion

from app.ai.assistant import MAX_CAPABILITY_STEPS, _system_prompt_for
from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityRegistry
from app.ai.llm import DEFAULT_TIMEOUT_SECONDS, LLMClient, ToolCall, get_llm_client
from app.ai.tool_discovery import (
    SEARCH_TOOL_NAME,
    ToolDiscovery,
    initial_tool_definitions,
    is_search_tool_call,
)
from app.config import settings

# The non-core action the scenario asks for. sleep.log is not core (ADR-0043),
# so the turn cannot call it at step one: it must be discovered first.
TARGET_TOOL = "sleep.log"

NON_CORE_ASK = (
    "Last night I went to bed at 11:40pm and woke up at 7:10am, and the quality "
    "was good — can you log that for me?"
)
FOLLOW_UP_ASK = "Can you also log the night before: bed at 10:50pm, woke up at 6:30am, quality 3."
DIRECT_ASK = "I slept from 12:15am to 6:45am last night, quality 4. Please log it."

# A synthetic tool result for the spike. Real execution goes through the trust
# spine and the database, which this script deliberately does not touch; the model
# only needs a plausible result so it can finish its answer. Nothing is written.
SYNTHETIC_TOOL_RESULT = {
    "log_id": "spike-synthetic-log",
    "summary": "Logged sleep for last night",
}

RETRY_BACKOFF_SECONDS = 1.0
# Same transient classification as ``app.ai.llm.RETRYABLE_LLM_EXCEPTIONS``, plus
# rate limiting (a burst of spike calls can hit one; the loop's retry set is
# deliberately narrow because it backs user-facing latency).
TRANSIENT_PROVIDER_ERRORS: tuple[type[BaseException], ...] = (
    litellm.Timeout,
    litellm.APIConnectionError,
    litellm.InternalServerError,
    litellm.ServiceUnavailableError,
    litellm.RateLimitError,
)


class ProviderError(RuntimeError):
    """The real provider failed after one retry; the run is not evidence."""


@dataclass
class StepRecord:
    """One model step: what it was offered, what it cost, what it called."""

    turn: str
    step: int
    offered_tools: int
    target_offered: bool
    prompt_tokens: int | None
    cached_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None
    cost_usd: float | None
    latency_ms: int
    first_event_ms: int | None
    cache_fields: dict[str, Any] = field(default_factory=dict)
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    text: str = ""


@dataclass
class TurnRecord:
    """One Conversation turn: its steps and whether the scenario advanced."""

    turn: str
    asks: str
    steps: int = 0
    answered: bool = False
    search_happened: bool = False
    target_called: bool = False
    target_arguments: dict[str, Any] | None = None
    target_arguments_valid: bool | None = None
    searched_queries: list[str] = field(default_factory=list)
    search_steps: list[int] = field(default_factory=list)
    target_steps: list[int] = field(default_factory=list)
    loaded_names: list[str] = field(default_factory=list)
    final_text: str = ""


def _tool_names(definitions: list[dict[str, Any]]) -> list[str]:
    return [definition["function"]["name"] for definition in definitions]


def _assistant_tool_call_message(text: str, tool_calls: list[ToolCall]) -> dict[str, Any]:
    """The assistant tool-call echo, byte-for-byte as the loop builds it."""
    return {
        "role": "assistant",
        "content": text or None,
        "tool_calls": [
            {
                "id": call.id,
                "type": "function",
                "function": {"name": call.name, "arguments": json.dumps(call.arguments)},
            }
            for call in tool_calls
        ],
    }


def _usage_numbers(
    usage: Any,
) -> tuple[int | None, int | None, int | None, int | None, float | None]:
    """Pull plain token numbers (and any cache fields LiteLLM exposes) out of usage."""
    if usage is None:
        return None, None, None, None, None
    dumped = usage.model_dump() if hasattr(usage, "model_dump") else dict(usage)
    prompt = dumped.get("prompt_tokens")
    output = dumped.get("completion_tokens")
    total = dumped.get("total_tokens")
    details = dumped.get("prompt_tokens_details") or {}
    cached = details.get("cached_tokens") if isinstance(details, dict) else None
    cost = dumped.get("cost")
    return prompt, output, total, cached, cost


def _cache_fields(usage: Any) -> dict[str, Any]:
    """Every cache-related token field LiteLLM's usage object carries.

    litellm 1.103.2 normalises DeepSeek's ``prompt_cache_hit_tokens`` /
    ``prompt_cache_miss_tokens`` into ``prompt_tokens_details.cached_tokens``;
    walking the dump instead of reading one field keeps this honest if a future
    litellm exposes creation/read fields separately.
    """
    if usage is None:
        return {}
    dumped = usage.model_dump() if hasattr(usage, "model_dump") else dict(usage)
    found: dict[str, Any] = {}
    for key, value in dumped.items():
        if "cache" in key.lower() and value is not None:
            found[key] = value
        if isinstance(value, dict):
            for nested_key, nested_value in value.items():
                if "cache" in nested_key.lower() and nested_value is not None:
                    found[f"{key}.{nested_key}"] = nested_value
    return found


async def _provider_step(
    client: LLMClient,
    system_prompt: str,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]],
) -> tuple[str, list[ToolCall], StepRecord]:
    """One streamed model step; retries once on a transient provider error.

    Mirrors ``LiteLLMClient.stream_chat`` (app/ai/llm.py) with
    ``include_usage`` added so token/cache fields are observable.
    """
    assert hasattr(client, "model"), "the spike needs the real LiteLLMClient, not a fake"
    kwargs: dict[str, Any] = {
        "model": client.model,  # type: ignore[attr-defined]
        "messages": [{"role": "system", "content": system_prompt}, *messages],
        "api_key": client.api_key or None,  # type: ignore[attr-defined]
        "stream": True,
        "stream_options": {"include_usage": True},
        "timeout": DEFAULT_TIMEOUT_SECONDS,
        "tools": tools,
        "tool_choice": "auto",
    }
    started = time.perf_counter()
    first_event_ms: int | None = None
    chunks: list[str] = []
    pending: dict[int, dict[str, str]] = {}
    usage: Any = None

    async def _attempt() -> None:
        nonlocal first_event_ms, usage
        response = await acompletion(**kwargs)
        async for chunk in response:
            if first_event_ms is None:
                first_event_ms = int((time.perf_counter() - started) * 1000)
            if getattr(chunk, "usage", None) is not None:
                usage = chunk.usage
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            text = getattr(delta, "content", None)
            if text:
                chunks.append(text)
            for fragment in getattr(delta, "tool_calls", None) or []:
                index = fragment.index if fragment.index is not None else 0
                slot = pending.setdefault(index, {"id": "", "name": "", "arguments": ""})
                if fragment.id:
                    slot["id"] = fragment.id
                if fragment.function is not None:
                    if fragment.function.name:
                        slot["name"] = fragment.function.name
                    if fragment.function.arguments:
                        slot["arguments"] += fragment.function.arguments

    try:
        await _attempt()
    except TRANSIENT_PROVIDER_ERRORS as exc:
        print(
            f"provider transient failure ({type(exc).__name__}) — retrying once",
            file=sys.stderr,
        )
        await asyncio.sleep(RETRY_BACKOFF_SECONDS)
        try:
            await _attempt()
        except Exception as retry_exc:  # noqa: BLE001 - re-raised as ProviderError below
            raise ProviderError(f"{type(retry_exc).__name__}: {retry_exc}") from retry_exc
    except Exception as exc:  # noqa: BLE001 - classified as a provider failure
        raise ProviderError(f"{type(exc).__name__}: {exc}") from exc

    latency_ms = int((time.perf_counter() - started) * 1000)
    tool_calls: list[ToolCall] = []
    for index in sorted(pending):
        slot = pending[index]
        try:
            arguments = json.loads(slot["arguments"]) if slot["arguments"] else {}
        except json.JSONDecodeError:
            arguments = {}
        tool_calls.append(ToolCall(id=slot["id"], name=slot["name"], arguments=arguments))

    prompt, output, total, cached, cost = _usage_numbers(usage)
    record = StepRecord(
        turn="",
        step=0,
        offered_tools=len(tools),
        target_offered=TARGET_TOOL.replace(".", "__") in _tool_names(tools),
        prompt_tokens=prompt,
        cached_tokens=cached,
        output_tokens=output,
        total_tokens=total,
        cost_usd=cost,
        latency_ms=latency_ms,
        first_event_ms=first_event_ms,
        cache_fields=_cache_fields(usage),
        tool_calls=[
            {"id": call.id, "name": call.name, "arguments": call.arguments} for call in tool_calls
        ],
        text="".join(chunks).strip(),
    )
    return "".join(chunks).strip(), tool_calls, record


class Spike:
    """Drive the discovery scenario against the real provider and collect evidence."""

    def __init__(self, client: LLMClient, registry: CapabilityRegistry):
        self.client = client
        self.registry = registry
        self.steps: list[StepRecord] = []
        self.turns: list[TurnRecord] = []
        self.cache_probe: dict[str, Any] = {}
        self.system_prompt = _system_prompt_for(datetime.now().astimezone())

    async def _step(
        self, turn: str, step_number: int, messages: list[dict], tools: list[dict]
    ) -> tuple[str, list[ToolCall], StepRecord]:
        text, calls, record = await _provider_step(self.client, self.system_prompt, messages, tools)
        record.turn = turn
        record.step = step_number
        self.steps.append(record)
        print(json.dumps({"kind": "step", **asdict(record)}, default=str), flush=True)
        return text, calls, record

    async def run_turn(
        self,
        turn: str,
        asks: str,
        history: list[dict[str, Any]],
        discovery: ToolDiscovery,
    ) -> tuple[TurnRecord, list[dict[str, Any]]]:
        """Reproduce ``stream_turn``'s step loop for one turn (no DB side effects)."""
        messages = [*history, {"role": "user", "content": asks}]
        tools = discovery.tool_definitions()
        turn_record = TurnRecord(turn=turn, asks=asks)
        for step_number in range(1, MAX_CAPABILITY_STEPS + 1):
            text, calls, record = await self._step(turn, step_number, messages, tools)
            turn_record.steps = step_number
            if not calls:
                turn_record.answered = True
                turn_record.final_text = text
                break
            messages.append(_assistant_tool_call_message(text, calls))
            for call in calls:
                if is_search_tool_call(call.name):
                    payload = discovery.search(call.arguments)
                    turn_record.search_happened = True
                    turn_record.searched_queries.append(str(call.arguments.get("query", "")))
                    turn_record.search_steps.append(step_number)
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call.id,
                            "name": SEARCH_TOOL_NAME,
                            "content": json.dumps(payload),
                        }
                    )
                    tools = discovery.tool_definitions()
                    continue

                capability = self.registry.resolve_tool(call.name)
                if capability is not None and capability.name == TARGET_TOOL:
                    turn_record.target_called = True
                    turn_record.target_steps.append(step_number)
                    turn_record.target_arguments = call.arguments
                    try:
                        capability.input_schema.model_validate(call.arguments)
                        turn_record.target_arguments_valid = True
                    except Exception:  # noqa: BLE001 - recorded, not raised
                        turn_record.target_arguments_valid = False
                # Synthetic result: the loop would run the trust spine here, but
                # the spike has no database and must not write user data.
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.id,
                        "name": call.name,
                        "content": json.dumps(SYNTHETIC_TOOL_RESULT),
                    }
                )
        turn_record.loaded_names = list(discovery.loaded_names)
        self.turns.append(turn_record)
        return turn_record, messages

    async def run_cache_probe(self) -> None:
        """Controlled A/B: same prompt, core tools vs core+loaded tools.

        DeepSeek's cache is automatic and account-wide, so this cannot force a
        genuinely cold call; a nonce in the probe message only keeps the probe
        independent of the turns. The comparison is the point: the B calls change
        one thing — an appended tool definition, exactly what
        ``ToolDiscovery.search`` does between two steps of a turn.
        """
        nonce = f"{time.time_ns()}"
        probe_messages = [
            {
                "role": "user",
                "content": f"Cache probe {nonce}: reply with the single word OK.",
            }
        ]
        core_tools = initial_tool_definitions(self.registry)
        loaded = ToolDiscovery(self.registry)
        loaded.search({"query": TARGET_TOOL, "limit": 1})
        loaded_tools = loaded.tool_definitions()

        plan = (
            ("probe-A-core-first", core_tools),
            ("probe-A-core-repeat", core_tools),
            ("probe-B-loaded-first", loaded_tools),
            ("probe-B-loaded-repeat", loaded_tools),
        )
        records: dict[str, StepRecord] = {}
        for label, tools in plan:
            _, calls, record = await self._step(label, 1, probe_messages, tools)
            if calls:
                print(
                    f"warning: cache probe {label} emitted a tool call "
                    f"{[call.name for call in calls]}",
                    file=sys.stderr,
                )
            records[label] = record

        # C: a new turn rebuilds the system prompt, whose clock line changes every
        # minute in production. Same messages and tools as A, one thing different:
        # the clock. This measures the cross-turn cache reset that discovery itself
        # does not cause but that bounds the value of carrying tools across turns.
        # Push the clock far enough that no earlier run can have cached this exact
        # prompt (DeepSeek's cache is account-wide and survives the process); the
        # measurement is about a changed clock line, not about a specific date.
        unique_day = 3_650 + time.time_ns() % 3_650
        new_turn_prompt = _system_prompt_for(
            datetime.now().astimezone() + timedelta(days=unique_day)
        )
        previous_prompt = self.system_prompt
        self.system_prompt = new_turn_prompt
        try:
            _, calls, record = await self._step("probe-C-new-clock", 1, probe_messages, core_tools)
        finally:
            self.system_prompt = previous_prompt
        if calls:
            print(
                f"warning: cache probe C emitted a tool call {[call.name for call in calls]}",
                file=sys.stderr,
            )
        records["probe-C-new-clock"] = record
        self.cache_probe = {
            "core_prefix_tokens": records["probe-A-core-first"].prompt_tokens,
            "core_repeat_cached_tokens": records["probe-A-core-repeat"].cached_tokens,
            "loaded_prefix_tokens": records["probe-B-loaded-first"].prompt_tokens,
            "loaded_repeat_cached_tokens": records["probe-B-loaded-repeat"].cached_tokens,
            # The number that answers the risk: how much of the request is still a
            # cache hit on the *first* call whose tools array grew.
            "cache_hit_on_grown_tools_prefix": records["probe-B-loaded-first"].cached_tokens,
            "extra_tokens_for_loaded_tool": (
                (records["probe-B-loaded-first"].prompt_tokens or 0)
                - (records["probe-A-core-first"].prompt_tokens or 0)
            ),
            "control_repeat_fraction": _fraction(
                records["probe-A-core-repeat"].cached_tokens,
                records["probe-A-core-repeat"].prompt_tokens,
            ),
            "grown_prefix_first_fraction": _fraction(
                records["probe-B-loaded-first"].cached_tokens,
                records["probe-A-core-first"].prompt_tokens,
            ),
            # A new turn's clock line changes; the cacheable prefix is then only
            # the static system prompt, not the tools array after the clock.
            "new_turn_cached_tokens": records["probe-C-new-clock"].cached_tokens,
            "new_turn_cached_fraction": _fraction(
                records["probe-C-new-clock"].cached_tokens,
                records["probe-C-new-clock"].prompt_tokens,
            ),
        }


def _fraction(part: int | None, whole: int | None) -> float | None:
    if part is None or not whole:
        return None
    return round(part / whole, 4)


def _fmt(value: Any) -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        return f"{value:.6f}" if value < 0.01 else f"{value:.4f}"
    if isinstance(value, int):
        return f"{value:,}"
    return str(value)


def print_table(steps: list[StepRecord], turns: list[TurnRecord]) -> None:
    headers = (
        "turn",
        "step",
        "offered",
        "prompt",
        "cached",
        "output",
        "cost_usd",
        "latency_ms",
        "tools_called",
    )
    rows = [
        (
            step.turn,
            str(step.step),
            str(step.offered_tools),
            _fmt(step.prompt_tokens),
            _fmt(step.cached_tokens),
            _fmt(step.output_tokens),
            _fmt(step.cost_usd),
            _fmt(step.latency_ms),
            ",".join(call["name"] for call in step.tool_calls) or "-",
        )
        for step in steps
    ]
    widths = [max(len(headers[i]), *(len(row[i]) for row in rows)) for i in range(len(headers))]
    print()
    print(" | ".join(header.ljust(widths[index]) for index, header in enumerate(headers)))
    print("-+-".join("-" * width for width in widths))
    for row in rows:
        print(" | ".join(value.ljust(widths[index]) for index, value in enumerate(row)))
    print()
    print("turns:")
    for turn in turns:
        print(
            f"  {turn.turn}: steps={turn.steps} answered={turn.answered} "
            f"search={turn.search_happened} target_called={turn.target_called} "
            f"args_valid={turn.target_arguments_valid} "
            f"search_steps={turn.search_steps} target_steps={turn.target_steps} "
            f"queries={turn.searched_queries} "
            f"args={turn.target_arguments} "
            f"loaded={turn.loaded_names} final_text={turn.final_text[:120]!r}"
        )


def build_verdict(spike: Spike) -> dict[str, Any]:
    """Read the evidence into the go/no-go ADR-0043 needs."""
    by_turn = {turn.turn: turn for turn in spike.turns}
    discovery_turn = by_turn.get("turn1-discovery")
    follow_up = by_turn.get("turn2-loaded-followup")
    direct_turn = by_turn.get("turn3-direct-full-catalog")

    search_happened = bool(discovery_turn and discovery_turn.search_happened)
    first_search_step = min(discovery_turn.search_steps) if search_happened else None
    first_target_step = (
        min(discovery_turn.target_steps)
        if discovery_turn is not None and discovery_turn.target_steps
        else None
    )
    target_called_after_search = bool(
        first_search_step is not None
        and first_target_step is not None
        and first_target_step > first_search_step
    )
    mutation_honoured = search_happened and target_called_after_search
    cache_hit = spike.cache_probe.get("cache_hit_on_grown_tools_prefix")
    core_prefix = spike.cache_probe.get("core_prefix_tokens")
    changed_prefix_reuses_cache = bool(
        cache_hit is not None and core_prefix is not None and cache_hit > 0
    )
    return {
        "kind": "verdict",
        "provider": getattr(spike.client, "model", "").split("/", 1)[0],
        "model": getattr(spike.client, "model", ""),
        "litellm_version": package_version("litellm"),
        "run_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "max_capability_steps": MAX_CAPABILITY_STEPS,
        "totals": {
            "steps": len(spike.steps),
            "prompt_tokens": sum(step.prompt_tokens or 0 for step in spike.steps),
            "cached_tokens": sum(step.cached_tokens or 0 for step in spike.steps),
            "output_tokens": sum(step.output_tokens or 0 for step in spike.steps),
            "cost_usd": round(sum(step.cost_usd or 0 for step in spike.steps), 6),
        },
        "catalog": {
            "visible_tools": len(
                [capability for capability in spike.registry.all() if not capability.hidden]
            ),
            "initial_tools": len(initial_tool_definitions(spike.registry)),
        },
        "mid_turn_tools_mutation_honoured": mutation_honoured,
        "search_happened": search_happened,
        "loaded_tool_called_after_search": target_called_after_search,
        "search_step": first_search_step,
        "loaded_tool_call_step": first_target_step,
        "loaded_tool_arguments_valid": (
            discovery_turn.target_arguments_valid if discovery_turn else None
        ),
        "follow_up_turn_with_tool_already_loaded": {
            "target_called": bool(follow_up and follow_up.target_called),
            "search_happened": bool(follow_up and follow_up.search_happened),
            "steps": follow_up.steps if follow_up else None,
        },
        "direct_full_catalog_no_search_call": bool(direct_turn and direct_turn.target_called),
        "changed_tools_prefix_still_cache_hits": changed_prefix_reuses_cache,
        "new_turn_clock_line_limits_cross_turn_cache": (
            spike.cache_probe.get("new_turn_cached_tokens") or 0
        )
        < (spike.cache_probe.get("core_repeat_cached_tokens") or 0),
        "cache_probe": spike.cache_probe,
        "fallback_required": not mutation_honoured,
        "notes": [
            "The step after a real tool call receives a synthetic tool result; no "
            "Capability is executed and no user data or database is touched.",
            "A cache hit on a grown tools prefix means DeepSeek reuses the leading "
            "token prefix; it does not by itself prove the whole prompt stayed cached.",
        ],
    }


async def main() -> int:
    client = get_llm_client(settings.simple_model)
    if not getattr(client, "api_key", ""):
        print(
            "setup error: LLM_API_KEY is not configured (expected in the gitignored root "
            ".env); no spike evidence was produced.",
            file=sys.stderr,
        )
        return 2
    registry = build_default_registry()
    initial = initial_tool_definitions(registry)
    full_catalog = [
        capability.tool_definition() for capability in registry.all() if not capability.hidden
    ]
    print(
        json.dumps(
            {
                "kind": "setup",
                "catalog_visible": len(full_catalog),
                "catalog_initial": len(initial),
                "non_core_visible": len(full_catalog) - len(initial) + 1,
                "target_tool": TARGET_TOOL,
                "search_tool": SEARCH_TOOL_NAME,
                "max_capability_steps": MAX_CAPABILITY_STEPS,
                "model": getattr(client, "model", ""),
            }
        ),
        flush=True,
    )

    spike = Spike(client, registry)
    try:
        # Turn 1: the real discovery flow — core only, search, loaded tool, answer.
        discovery = ToolDiscovery(registry)
        turn1, _ = await spike.run_turn("turn1-discovery", NON_CORE_ASK, [], discovery)
        # A real follow-up turn sees only persisted user/assistant text (the
        # loop's ``_to_chat_messages`` drops tool exchanges), so replay that shape.
        turn1_history = [
            {"role": "user", "content": NON_CORE_ASK},
            {"role": "assistant", "content": turn1.final_text},
        ]

        # Turn 2: follow-up with the tool already loaded from step one. This is
        # the shape ADR-0043's fallback would produce (a carried loaded set), and
        # the cache comparison for a tools prefix that is stable across turns.
        # Production today starts every turn core-only; this measures the
        # alternative, not the shipped path.
        follow_discovery = ToolDiscovery(registry)
        follow_discovery.search({"query": TARGET_TOOL, "limit": 1})
        await spike.run_turn(
            "turn2-loaded-followup", FOLLOW_UP_ASK, turn1_history, follow_discovery
        )

        # Controlled cache A/B: identical prompt, tools unchanged vs tools grown.
        await spike.run_cache_probe()

        # Turn 3: no-search direct call with the full visible catalog offered, the
        # no-starvation comparison and the full-catalog cost baseline.
        full_discovery = _FullCatalogDiscovery(registry, full_catalog)
        await spike.run_turn("turn3-direct-full-catalog", DIRECT_ASK, [], full_discovery)
    except ProviderError as exc:
        print(json.dumps({"kind": "provider_error", "error": str(exc)}), flush=True)
        print(f"spike blocked: real provider error — {exc}", file=sys.stderr)
        return 1

    print_table(spike.steps, spike.turns)
    verdict = build_verdict(spike)
    print(json.dumps(verdict, indent=2, default=str))
    return 0


class _FullCatalogDiscovery(ToolDiscovery):
    """A ``ToolDiscovery`` that offers the full visible catalog instead of the core.

    Turn 3 asks the same non-core action with every schema offered, so it must
    call ``sleep__log`` directly with no discovery step. That is the
    no-starvation comparison: discovery changes what is *offered*, and the model
    can still call a visible tool when it is offered.
    """

    def __init__(self, registry: CapabilityRegistry, definitions: list[dict[str, Any]]):
        super().__init__(registry)
        self._definitions = definitions

    def tool_definitions(self) -> list[dict[str, Any]]:
        return self._definitions


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
