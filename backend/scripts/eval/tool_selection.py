"""Tool-selection eval for the Assistant's tool surface (issue #304).

The Assistant's tool selection was retuned by judgement: the core set, the
discovery prompt and the descriptions were changed from production frequencies
and post-hoc incident reading, never measured on a fixed ask set. This harness
turns a sanitized sample of real asks into a repeatable measurement.

Two modes:

* **offline** (default, no network): validate the committed seed and report
  whether each expected tool is *offered at step one* (core), only *loadable*
  through ``assistant__search_tools``, or **missing** (invisible/renamed — a
  seed or registry bug). Exit code 1 if any expected tool is missing.
* **``--live``** (gated by ``JARVIS_EVAL_LIVE=1``): run each ask through the real
  model with exactly the exposure an Assistant turn gets — the same system
  prompt and the same core + ``assistant__search_tools`` tool array, with search
  handled by the real ``ToolDiscovery`` — and report the chosen tool, steps,
  latency and tokens for hit@1 / hit@loaded / no-match. Not part of CI (cost).

The seed (``tests/evals/tool_selection_seed.jsonl``, ≤50 asks) is derived from
the read-only local production conversation snapshot and its ``limitations``
table, then sanitized: names, dates, weights, brands, locations, links and every
personal detail are rewritten to generic equivalents. ``assert_sanitized`` and
the seed tests keep it that way.

Usage::

    uv run python scripts/eval/tool_selection.py                 # offline
    JARVIS_EVAL_LIVE=1 uv run python scripts/eval/tool_selection.py --live
    make eval-tools                                              # offline
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

SEED_PATH = BACKEND_DIR / "tests" / "evals" / "tool_selection_seed.jsonl"

#: The seed stays small enough to run in one live sweep and cheap to regenerate.
MAX_CASES = 50

#: Live mode must be opted into: it spends real API tokens.
LIVE_ENV_VAR = "JARVIS_EVAL_LIVE"

#: Purpose recorded on telemetry rows made by a live run.
LIVE_PURPOSE = "tool_selection_eval"

VALID_ORIGINS = frozenset({"conversation", "limitation"})

# Sanitization guard: the seed must never carry an email, URL, or phone-like run
# of digits (dates and durations are fine; a long digit run is an identifier).
_FORBIDDEN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("email", re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")),
    ("url", re.compile(r"https?://|www\.", re.IGNORECASE)),
    ("phone-like digit run", re.compile(r"\d{6,}")),
)


class SeedError(ValueError):
    """The committed seed is malformed, unsanitized, or points at a bad tool."""


@dataclass(frozen=True)
class SeedCase:
    """One sanitized ask plus the tool (or behaviour) it should reach."""

    id: str
    ask: str
    expected_tool: str | None
    alternatives: tuple[str, ...]
    expected_behaviour: str
    origin: str

    @property
    def acceptable_tools(self) -> frozenset[str]:
        """Every tool that counts as selecting the right capability."""
        if self.expected_tool is None:
            return frozenset()
        return frozenset({self.expected_tool, *self.alternatives})


@dataclass
class CaseResult:
    """The live outcome for one case."""

    case: SeedCase
    chosen: list[str] = field(default_factory=list)
    steps: int = 0
    latency_ms: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    error: str | None = None

    @property
    def hit_at_1(self) -> bool:
        if self.case.expected_tool is None:
            return self._no_tool_handled
        return bool(self.chosen) and self.chosen[0] in self.case.acceptable_tools

    @property
    def hit_at_loaded(self) -> bool:
        if self.case.expected_tool is None:
            return self._no_tool_handled
        return any(tool in self.case.acceptable_tools for tool in self.chosen)

    @property
    def no_match(self) -> bool:
        return not self.chosen

    @property
    def _no_tool_handled(self) -> bool:
        # A case where no capability exists is handled correctly by answering
        # without a tool or by reporting the limitation.
        return not self.chosen or self.chosen == ["assistant__report_limitation"]


# --- Seed loading + validation ---------------------------------------------


def _registry():
    from app.ai.capabilities import build_default_registry

    return build_default_registry()


def assert_sanitized(text: str) -> None:
    """Reject personal data that must never be committed to the seed."""
    for label, pattern in _FORBIDDEN_PATTERNS:
        if pattern.search(text):
            raise SeedError(f"unsanitized {label} in seed text: {text!r}")


def _parse_case(raw: dict, registry) -> SeedCase:
    required = {
        "id",
        "ask",
        "expected_tool",
        "alternatives",
        "expected_behaviour",
        "origin",
    }
    missing = required - set(raw)
    if missing:
        raise SeedError(f"seed row missing fields {sorted(missing)}: {raw!r}")

    case_id = raw["id"]
    ask = raw["ask"]
    expected_tool = raw["expected_tool"]
    alternatives = raw["alternatives"]
    expected_behaviour = raw["expected_behaviour"]
    origin = raw["origin"]

    if not isinstance(case_id, str) or not case_id.strip():
        raise SeedError(f"seed row has no id: {raw!r}")
    if not isinstance(ask, str) or not ask.strip():
        raise SeedError(f"seed row {case_id} has an empty ask")
    if not isinstance(expected_behaviour, str) or not expected_behaviour.strip():
        raise SeedError(f"seed row {case_id} has no expected behaviour")
    if origin not in VALID_ORIGINS:
        raise SeedError(f"seed row {case_id} has unknown origin {origin!r}")
    if not isinstance(alternatives, list) or not all(
        isinstance(alternative, str) for alternative in alternatives
    ):
        raise SeedError(f"seed row {case_id} alternatives must be a list of strings")
    if expected_tool is not None and not isinstance(expected_tool, str):
        raise SeedError(f"seed row {case_id} expected_tool must be a string or null")

    assert_sanitized(ask)
    assert_sanitized(expected_behaviour)

    for tool in [expected_tool, *alternatives]:
        if tool is None:
            continue
        capability = registry.resolve_tool(tool)
        if capability is None:
            raise SeedError(f"seed row {case_id} names unknown tool {tool!r}")
        if capability.hidden:
            raise SeedError(f"seed row {case_id} names hidden tool {tool!r}")
        if not tool.startswith(capability.name.split(".", 1)[0]):
            raise SeedError(f"seed row {case_id} tool {tool!r} must use provider form")

    return SeedCase(
        id=case_id,
        ask=ask,
        expected_tool=expected_tool,
        alternatives=tuple(alternatives),
        expected_behaviour=expected_behaviour,
        origin=origin,
    )


def load_seed(path: Path = SEED_PATH) -> list[SeedCase]:
    """Parse and validate the committed seed; raise :class:`SeedError` on a bad row."""
    if not path.exists():
        raise SeedError(f"seed not found: {path}")

    registry = _registry()
    cases: list[SeedCase] = []
    seen_ids: set[str] = set()
    for line_number, line in enumerate(path.read_text().splitlines(), start=1):
        if not line.strip():
            continue
        try:
            raw = json.loads(line)
        except json.JSONDecodeError as exc:
            raise SeedError(f"seed line {line_number} is not JSON: {exc}") from exc
        case = _parse_case(raw, registry)
        if case.id in seen_ids:
            raise SeedError(f"duplicate seed id {case.id!r}")
        seen_ids.add(case.id)
        cases.append(case)

    if not cases:
        raise SeedError("seed is empty")
    if len(cases) > MAX_CASES:
        raise SeedError(f"seed has {len(cases)} cases; the cap is {MAX_CASES}")
    return cases


# --- Offline coverage ------------------------------------------------------


def _coverage(case: SeedCase, registry) -> str:
    """Where the expected tool sits relative to step one's offered set."""
    from app.ai.tool_discovery import initial_tool_definitions

    if case.expected_tool is None:
        return "no_tool"
    offered = {definition["function"]["name"] for definition in initial_tool_definitions(registry)}
    capability = registry.resolve_tool(case.expected_tool)
    if capability is None or capability.hidden:
        return "missing"
    return "core" if case.expected_tool in offered else "loadable"


def offline_report(cases: list[SeedCase], registry) -> int:
    """Print the seed's step-one coverage; return a shell exit code."""
    counts = {"core": 0, "loadable": 0, "missing": 0, "no_tool": 0}
    rows = []
    for case in cases:
        coverage = _coverage(case, registry)
        counts[coverage] += 1
        rows.append((case, coverage))

    width = max(len(case.id) for case, _ in rows)
    print(f"tool-selection seed: {len(cases)} asks ({SEED_PATH.name})")
    print(f"{'id':<{width}}  {'coverage':<9}  expected tool / behaviour")
    print(f"{'-' * width}  {'-' * 9}  {'-' * 44}")
    for case, coverage in rows:
        target = case.expected_tool or "(no tool: report the limitation)"
        print(f"{case.id:<{width}}  {coverage:<9}  {target} — {case.expected_behaviour}")

    measurable = len(cases) - counts["no_tool"]
    print()
    print(f"core (offered at step 1): {counts['core']} / {measurable}")
    print(f"loadable via search:      {counts['loadable']} / {measurable}")
    print(f"missing (bad seed):       {counts['missing']}")
    print(f"no-capability asks:       {counts['no_tool']}")
    if counts["missing"]:
        print()
        print("FAIL: every expected tool must be visible to the Assistant.")
        return 1
    print()
    print("OK: every expected tool is reachable from the Assistant's tool surface.")
    return 0


# --- Live mode -------------------------------------------------------------


def _assistant_tool_call_message(text: str, calls) -> dict:
    return {
        "role": "assistant",
        "content": text or None,
        "tool_calls": [
            {
                "id": call.id,
                "type": "function",
                "function": {"name": call.name, "arguments": json.dumps(call.arguments)},
            }
            for call in calls
        ],
    }


async def run_live_case(client, case: SeedCase, registry) -> CaseResult:
    """Run one ask through the Assistant's real step-one exposure.

    The model is offered exactly what ``stream_turn`` offers (the same system
    prompt and core + meta-tool array); a search is handled by the real
    ``ToolDiscovery`` so the loaded tools appear on the next step. The first real
    (non-search) tool call ends the case: this measures *selection*, it never
    executes a Capability or writes domain data.
    """
    from app.ai import telemetry, tool_discovery
    from app.ai.assistant import MAX_CAPABILITY_STEPS, _system_prompt_for

    discovery = tool_discovery.ToolDiscovery(registry)
    tools = discovery.tool_definitions()
    messages: list[dict] = [{"role": "user", "content": case.ask}]
    system_prompt = _system_prompt_for(datetime.now())
    result = CaseResult(case=case)
    records: list[telemetry.LLMCallRecord] = []

    try:
        for step in range(1, MAX_CAPABILITY_STEPS + 1):
            result.steps = step
            calls = []
            with telemetry.llm_call_scope(LIVE_PURPOSE, step_index=step, sink=records.append):
                stream = client.stream_chat(messages, system_prompt=system_prompt, tools=tools)
            async for chunk in stream:
                if chunk.tool_call:
                    calls.append(chunk.tool_call)

            if not calls:
                break
            result.chosen.extend(
                call.name for call in calls if not tool_discovery.is_search_tool_call(call.name)
            )
            if result.chosen:
                break

            messages.append(_assistant_tool_call_message("", calls))
            for call in calls:
                payload = discovery.search(call.arguments)
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.id,
                        "name": tool_discovery.SEARCH_TOOL_NAME,
                        "content": json.dumps(payload),
                    }
                )
            tools = discovery.tool_definitions()
    except Exception as exc:  # a live failure is a data point, not a crash
        result.error = f"{type(exc).__name__}: {exc}"

    result.latency_ms = sum(record.latency_ms for record in records)
    result.input_tokens = sum(record.input_tokens or 0 for record in records)
    result.output_tokens = sum(record.output_tokens or 0 for record in records)
    return result


async def live_report(cases: list[SeedCase], registry, *, limit: int | None) -> int:
    """Run the live sweep and print hit@1 / hit@loaded / no-match totals."""
    if os.environ.get(LIVE_ENV_VAR) != "1":
        print(
            f"live mode is gated: set {LIVE_ENV_VAR}=1 to spend real model calls, e.g.\n"
            f"  {LIVE_ENV_VAR}=1 uv run python scripts/eval/tool_selection.py --live"
        )
        return 2

    from app.ai.llm import LiteLLMClient
    from app.config import settings

    if not settings.llm_api_key:
        print("live mode needs LLM_API_KEY in the backend .env")
        return 2

    selected = cases[:limit] if limit else cases
    client = LiteLLMClient(model=settings.llm_model, api_key=settings.llm_api_key)
    print(f"live tool-selection eval: {len(selected)} asks, model={settings.llm_model}")
    header = (
        f"{'id':<6}  {'hit@1':<5}  {'loaded':<6}  {'steps':<5}  "
        f"{'latency':>8}  {'tokens':>10}  chosen"
    )
    print(header)

    results = []
    for case in selected:
        result = await run_live_case(client, case, registry)
        results.append(result)
        expected = case.expected_tool or "(no tool)"
        chosen = ",".join(result.chosen) or "-"
        tokens = f"{result.input_tokens}/{result.output_tokens}"
        print(
            f"{case.id:<6}  {str(result.hit_at_1):<5}  {str(result.hit_at_loaded):<6}  "
            f"{result.steps:<5}  {result.latency_ms:>6}ms  {tokens:>10}  {chosen}  "
            f"(expected {expected})" + (f"  ERROR {result.error}" if result.error else "")
        )

    total = len(results)
    hit1 = sum(result.hit_at_1 for result in results)
    loaded = sum(result.hit_at_loaded for result in results)
    no_match = sum(result.no_match for result in results)
    errors = sum(1 for result in results if result.error)
    latency = sum(result.latency_ms for result in results)
    tokens_in = sum(result.input_tokens for result in results)
    tokens_out = sum(result.output_tokens for result in results)
    print()
    print(f"hit@1:      {hit1} / {total}")
    print(f"hit@loaded: {loaded} / {total}")
    print(f"no-match:   {no_match} / {total}")
    print(f"errors:     {errors} / {total}")
    print(f"latency:    {latency} ms total ({latency // max(total, 1)} ms/ask)")
    print(f"tokens:     {tokens_in} in / {tokens_out} out")
    print()
    print(
        "legend: hit@1 = first tool called is the expected tool (or an accepted "
        "alternative); hit@loaded = the expected tool was reached anywhere in the "
        "turn; no-match = the model called no tool."
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--live",
        action="store_true",
        help=f"run the real model (requires {LIVE_ENV_VAR}=1 and an API key)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="only run the first N asks (live mode; useful for a cheap smoke run)",
    )
    args = parser.parse_args(argv)

    registry = _registry()
    try:
        cases = load_seed()
    except SeedError as exc:
        print(f"seed error: {exc}")
        return 2

    if args.live:
        return asyncio.run(live_report(cases, registry, limit=args.limit))
    return offline_report(cases, registry)


if __name__ == "__main__":
    raise SystemExit(main())
