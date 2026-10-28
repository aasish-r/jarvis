"""The tool-selection eval seed and harness (issue #304, T5).

The committed seed must stay sanitized, small, and pointed at tools the
Assistant's surface actually reaches; offline mode must run with no network and
report coverage; live mode must stay behind its env-var gate.
"""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).parents[1]
SCRIPT_PATH = BACKEND_DIR / "scripts" / "eval" / "tool_selection.py"


def _load_script():
    spec = importlib.util.spec_from_file_location("tool_selection_eval", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    # Register before executing: the script's `from __future__ import annotations`
    # makes dataclasses resolve its annotations through sys.modules.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


eval_tools = _load_script()


def test_the_seed_loads_and_stays_within_the_case_cap():
    cases = eval_tools.load_seed()

    assert cases
    assert len(cases) <= eval_tools.MAX_CASES
    assert len({case.id for case in cases}) == len(cases)
    assert all(case.ask.strip() for case in cases)


def test_the_seed_draws_on_both_production_sources():
    origins = {case.origin for case in eval_tools.load_seed()}

    assert origins == {"conversation", "limitation"}


def test_every_expected_tool_is_reachable_from_the_assistant_surface(capsys):
    cases = eval_tools.load_seed()
    registry = eval_tools._registry()

    exit_code = eval_tools.offline_report(cases, registry)

    assert exit_code == 0
    output = capsys.readouterr().out
    assert "missing (bad seed):       0" in output
    assert "core (offered at step 1)" in output
    assert "loadable via search" in output


def test_offline_mode_is_the_default_and_runs_without_live_gate(capsys, monkeypatch):
    monkeypatch.delenv(eval_tools.LIVE_ENV_VAR, raising=False)

    exit_code = eval_tools.main([])

    assert exit_code == 0
    assert "OK: every expected tool is reachable" in capsys.readouterr().out


def test_live_mode_is_gated_by_the_environment(capsys, monkeypatch):
    monkeypatch.delenv(eval_tools.LIVE_ENV_VAR, raising=False)

    exit_code = eval_tools.main(["--live"])

    assert exit_code == 2
    assert eval_tools.LIVE_ENV_VAR in capsys.readouterr().out


def test_the_seed_rejects_personal_data(tmp_path):
    seed_path = tmp_path / "seed.jsonl"
    seed_path.write_text(
        json.dumps(
            {
                "id": "bad-1",
                "ask": "email me at someone@example.com about the plan",
                "expected_tool": "tasks__list",
                "alternatives": [],
                "expected_behaviour": "list tasks",
                "origin": "conversation",
            }
        )
    )

    with pytest.raises(eval_tools.SeedError, match="unsanitized email"):
        eval_tools.load_seed(seed_path)


def test_the_seed_rejects_unknown_tools(tmp_path):
    seed_path = tmp_path / "seed.jsonl"
    seed_path.write_text(
        json.dumps(
            {
                "id": "bad-2",
                "ask": "do something",
                "expected_tool": "tasks__not_a_tool",
                "alternatives": [],
                "expected_behaviour": "nothing",
                "origin": "conversation",
            }
        )
    )

    with pytest.raises(eval_tools.SeedError, match="unknown tool"):
        eval_tools.load_seed(seed_path)


def test_the_seed_rejects_urls(tmp_path):
    seed_path = tmp_path / "seed.jsonl"
    seed_path.write_text(
        json.dumps(
            {
                "id": "bad-3",
                "ask": "save https://example.com/page to my list",
                "expected_tool": "notes__add",
                "alternatives": [],
                "expected_behaviour": "save the link",
                "origin": "conversation",
            }
        )
    )

    with pytest.raises(eval_tools.SeedError, match="unsanitized url"):
        eval_tools.load_seed(seed_path)
