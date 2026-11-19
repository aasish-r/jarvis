"""Tests for the docs scripts: the drift check and the capabilities generator.

Run with either:

    python3 -m unittest discover -s scripts/docs -p 'test_*.py'
    cd backend && uv run pytest ../scripts/docs
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_drift  # noqa: E402
import gen_capabilities  # noqa: E402


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


class ParseCoversTest(unittest.TestCase):
    def test_block_list(self) -> None:
        text = textwrap.dedent(
            """\
            ---
            title: Tasks
            covers:
              - backend/app/domains/tasks/**
              - "frontend/src/pages/Tasks.tsx"  # the screen
            sidebar:
              order: 2
            ---
            covers:
              - not/frontmatter/**
            """
        )
        self.assertEqual(
            check_drift.parse_covers(text),
            ["backend/app/domains/tasks/**", "frontend/src/pages/Tasks.tsx"],
        )

    def test_inline_and_empty(self) -> None:
        self.assertEqual(
            check_drift.parse_covers("---\ncovers: [a/**, 'b.py']\n---\n"), ["a/**", "b.py"]
        )
        self.assertEqual(check_drift.parse_covers("---\ncovers: []\n---\n"), [])
        self.assertEqual(check_drift.parse_covers("no frontmatter"), [])


class GlobTest(unittest.TestCase):
    def test_double_star_spans_directories(self) -> None:
        self.assertTrue(
            check_drift.matches(
                "backend/app/domains/tasks/service.py", "backend/app/domains/tasks/**"
            )
        )
        self.assertTrue(
            check_drift.matches("backend/app/domains/tasks/a/b.py", "backend/app/domains/tasks/**")
        )
        self.assertFalse(
            check_drift.matches("backend/app/domains/tasksx/a.py", "backend/app/domains/tasks/**")
        )

    def test_directory_entry_covers_everything_under_it(self) -> None:
        self.assertTrue(check_drift.matches("backend/app/domains/tasks/a/b.py", "backend/app/domains/tasks/"))
        self.assertTrue(check_drift.matches("backend/app/ai/capabilities/x.py", "backend/app/ai/capabilities"))
        self.assertFalse(check_drift.matches("backend/app/ai/capabilitiesx/x.py", "backend/app/ai/capabilities"))

    def test_single_star_stays_in_directory(self) -> None:
        self.assertTrue(
            check_drift.matches("frontend/src/pages/Money.tsx", "frontend/src/pages/Money*.tsx")
        )
        self.assertTrue(
            check_drift.matches("frontend/src/pages/MoneyPane.tsx", "frontend/src/pages/Money*.tsx")
        )
        self.assertFalse(
            check_drift.matches("frontend/src/pages/x/Money.tsx", "frontend/src/pages/Money*.tsx")
        )
        self.assertTrue(check_drift.matches("a/b/c/x.py", "**/x.py"))


class FindDriftTest(unittest.TestCase):
    pages = [
        check_drift.Page("docs/tasks.md", ["backend/app/domains/tasks/**"]),
        check_drift.Page(
            "docs/money.md", ["backend/app/domains/finance/**", "frontend/src/pages/Money.tsx"]
        ),
        check_drift.Page("docs/empty.md", []),
    ]

    def test_reports_page_when_code_changed_alone(self) -> None:
        drifts = check_drift.find_drift(
            self.pages, ["backend/app/domains/tasks/service.py", "README.md"]
        )
        self.assertEqual([d.page.path for d in drifts], ["docs/tasks.md"])
        self.assertEqual(drifts[0].changed, ["backend/app/domains/tasks/service.py"])

    def test_page_updated_with_code_is_not_reported(self) -> None:
        drifts = check_drift.find_drift(
            self.pages, ["backend/app/domains/tasks/service.py", "docs/tasks.md"]
        )
        self.assertEqual(drifts, [])

    def test_uncovered_lists_watched_files_only(self) -> None:
        changed = [
            "backend/app/domains/newthing/service.py",
            "backend/app/main.py",
            "frontend/src/pages/Money.tsx",
        ]
        self.assertEqual(
            check_drift.find_uncovered(self.pages, changed),
            ["backend/app/domains/newthing/service.py"],
        )


class EndToEndDriftTest(unittest.TestCase):
    """The real script against a throwaway git repo."""

    def test_since_and_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            _git(repo, "init", "-q")
            _git(repo, "config", "user.email", "t@example.com")
            _git(repo, "config", "user.name", "t")
            docs = repo / check_drift.DOCS_DIR / "modules"
            docs.mkdir(parents=True)
            (docs / "goals.md").write_text(
                "---\ntitle: Goals\ncovers:\n  - backend/goals/**\n---\nHi\n"
            )
            (repo / "backend/goals").mkdir(parents=True)
            (repo / "backend/goals/service.py").write_text("x = 1\n")
            _git(repo, "add", ".")
            _git(repo, "commit", "-qm", "base")
            base = _git(repo, "rev-parse", "HEAD")

            (repo / "backend/goals/service.py").write_text("x = 2\n")
            _git(repo, "commit", "-qam", "code only")

            pages = check_drift.load_pages(repo)
            changed = check_drift.changed_files(base, repo)
            self.assertEqual(changed, ["backend/goals/service.py"])
            drifts = check_drift.find_drift(pages, changed)
            self.assertEqual(
                [d.page.path for d in drifts], ["docs-site/src/content/docs/modules/goals.md"]
            )

            script = Path(check_drift.__file__)
            for strict, expected in ((False, 0), (True, 1)):
                # Run a copy inside the temp repo so REPO_ROOT resolves there.
                target = repo / "scripts/docs/check_drift.py"
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(script.read_text())
                args = [sys.executable, str(target), "--since", base] + (
                    ["--strict"] if strict else []
                )
                result = subprocess.run(args, cwd=repo, capture_output=True, text=True)
                self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
                self.assertIn("modules/goals.md", result.stdout)

            (docs / "goals.md").write_text(
                "---\ntitle: Goals\ncovers:\n  - backend/goals/**\n---\nNew\n"
            )
            _git(repo, "commit", "-qam", "docs too")
            changed = check_drift.changed_files(base, repo)
            self.assertEqual(check_drift.find_drift(check_drift.load_pages(repo), changed), [])


class GenCapabilitiesTest(unittest.TestCase):
    def test_committed_page_is_current(self) -> None:
        output = gen_capabilities.OUTPUT_FILE
        self.assertTrue(output.exists(), "run python3 scripts/docs/gen_capabilities.py")
        self.assertEqual(output.read_text(encoding="utf-8"), gen_capabilities.generate())

    def test_reads_every_registered_capability(self) -> None:
        caps = gen_capabilities.read_capabilities()
        names = [c.name for c in caps]
        self.assertEqual(len(names), len(set(names)), "duplicate capability names")
        self.assertIn("tasks.create", names)
        self.assertTrue(all(c.scope in {"read", "write", "destructive"} for c in caps))
        decisions = {d.domain: d for d in gen_capabilities.read_coverage()}
        self.assertEqual(decisions["tasks"].primary_write, "tasks.create")
        self.assertFalse(decisions["audit"].covered)
        # Every declared primary write is a real, registered capability.
        for d in decisions.values():
            if d.primary_write:
                self.assertIn(d.primary_write, names, d.domain)

    def test_render_marks_kinds_and_banner(self) -> None:
        caps = [
            gen_capabilities.CapabilityInfo(
                "x.list", "List xs. Use when asked.", "read", False, "x.py"
            ),
            gen_capabilities.CapabilityInfo(
                "x.drop", "Delete an x: pass id.", "destructive", False, "x.py"
            ),
            gen_capabilities.CapabilityInfo("x.restore", "Undo.", "write", True, "x.py"),
        ]
        decisions = [
            gen_capabilities.Decision("x", True, primary_write="x.drop"),
            gen_capabilities.Decision("y", False, reason="Not yet.", follow_up="#1"),
            gen_capabilities.Decision("z", False, reason="Plumbing.", follow_up="internal, never"),
        ]
        page = gen_capabilities.render(caps, decisions, Path("/nonexistent"))
        self.assertIn("DO NOT EDIT", page)
        self.assertIn("| `x.list` | List xs. | Answers |", page)
        self.assertIn("| `x.drop` | Delete an x. | Asks you first |", page)
        self.assertNotIn("x.restore", page)
        self.assertIn("| Y | Not yet. |", page)
        self.assertNotIn("Plumbing", page)


if __name__ == "__main__":
    unittest.main()
