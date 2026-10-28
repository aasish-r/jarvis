"""The Assistant's coverage contract is a reviewed decision, not an omission.

``app/ai/capabilities/coverage.py`` declares, for every domain directory, either
a covered surface (visible read + declared primary write) or an explicit
exemption. These tests are the enforcement: the suite fails when a domain is
added without a decision, when a declared write was renamed/hidden, and when the
docs over-claim while user-facing exemptions still exist (epic #299, T1/#300).
"""

from __future__ import annotations

from pathlib import Path

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.coverage import (
    DOMAIN_COVERAGE,
    Covered,
    Exempt,
    coverage_table,
    domain_directories,
    read_capabilities,
    user_facing_exemptions,
    validate_coverage,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def _problems_as_failure(problems: list[str]) -> str:
    return "\n".join([*problems, "", "Coverage table:", "", coverage_table()])


def test_every_domain_has_a_coverage_decision():
    problems = validate_coverage()
    assert not problems, _problems_as_failure(problems)


def test_a_new_domain_without_a_decision_fails_with_an_actionable_message():
    domains = (*domain_directories(), "brand_new_domain")

    problems = validate_coverage(domains=domains)

    assert any("brand_new_domain" in problem for problem in problems)
    assert any("coverage.py" in problem for problem in problems)
    assert any("Covered(" in problem for problem in problems)


def test_a_stale_decision_for_a_removed_domain_fails():
    domains = tuple(domain for domain in domain_directories() if domain != "tasks")

    problems = validate_coverage(domains=domains)

    assert any(problem.startswith("tasks:") and "no such domain" in problem for problem in problems)


def test_a_covered_read_only_domain_needs_a_reason():
    contract = {"tasks": Covered()}

    problems = validate_coverage(domains=("tasks",), contract=contract)

    assert any("read_only_reason" in problem for problem in problems)


def test_a_covered_read_only_domain_is_valid():
    contract = {"tasks": Covered(read_only_reason="aggregated from other domains")}

    problems = validate_coverage(domains=("tasks",), contract=contract)

    assert problems == []


def test_a_covered_domain_cannot_be_both_writable_and_read_only():
    contract = {"tasks": Covered(primary_write="tasks.create", read_only_reason="why not")}

    problems = validate_coverage(domains=("tasks",), contract=contract)

    assert any("read-only or writable, not both" in problem for problem in problems)


def test_a_covered_domain_without_a_visible_read_fails():
    contract = {"limitations": Covered(primary_write="assistant.report_limitation")}

    problems = validate_coverage(domains=("limitations",), contract=contract)

    assert any("no visible read capability" in problem for problem in problems)


def test_a_declared_primary_write_that_no_longer_exists_fails():
    contract = {"tasks": Covered(primary_write="tasks.no_longer_exists")}

    problems = validate_coverage(domains=("tasks",), contract=contract)

    assert any(
        "tasks.no_longer_exists" in problem and "no longer exists" in problem
        for problem in problems
    )


def test_a_declared_primary_write_that_is_hidden_fails():
    contract = {"memory": Covered(primary_write="memory.restore")}

    problems = validate_coverage(domains=("memory",), contract=contract)

    assert any("memory.restore" in problem and "hidden" in problem for problem in problems)


def test_a_declared_primary_write_must_be_a_write():
    contract = {"settings": Covered(primary_write="settings.read")}

    problems = validate_coverage(domains=("settings",), contract=contract)

    assert any("settings.read" in problem and "permission scope" in problem for problem in problems)


def test_an_empty_exemption_fails():
    contract = {"tasks": Exempt(reason="", follow_up="")}

    problems = validate_coverage(domains=("tasks",), contract=contract)

    assert any("no reason" in problem for problem in problems)
    assert any("no follow-up" in problem for problem in problems)


def test_reads_are_derived_from_the_registry():
    registry = build_default_registry()

    assert read_capabilities("tasks", registry) == ("tasks.list",)
    assert read_capabilities("coaching", registry) == (
        "coaching.board_context",
        "coaching.methods",
        "coaching.plan_vs_actual",
        "coaching.review_day",
    )


def test_the_coverage_table_names_every_domain():
    table = coverage_table()

    for domain in DOMAIN_COVERAGE:
        assert f"`{domain}`" in table
    assert "| covered |" in table
    assert "| exempt |" in table


def test_docs_do_not_claim_every_module_while_user_facing_exemptions_exist():
    if not user_facing_exemptions():
        return

    for path in (
        REPO_ROOT / "docs/architecture.md",
        REPO_ROOT / "GLOSSARY.md",
        REPO_ROOT / "AGENTS.md",
    ):
        text = path.read_text()
        assert "across every module" not in text, (
            f"{path.relative_to(REPO_ROOT)} still claims actions across every module, "
            f"but these domains have user-facing coverage exemptions: "
            f"{', '.join(user_facing_exemptions())}. Say 'across every module it "
            f"exposes' and point at backend/app/ai/capabilities/coverage.py."
        )
