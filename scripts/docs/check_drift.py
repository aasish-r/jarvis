#!/usr/bin/env python3
"""Report docs pages whose covered code changed while the page did not.

Every page under ``docs-site/src/content/docs/`` lists, in its ``covers:``
frontmatter, the repo path globs whose behaviour it describes. This script
diffs the repo against a base commit, maps each changed file to the pages that
cover it, and prints every page whose code changed while the page itself did
not. Code wins: a reported page is a page to update, never code to revert.

Usage (from anywhere in the repo)::

    python3 scripts/docs/check_drift.py --since origin/main
    python3 scripts/docs/check_drift.py --since HEAD~1 --strict
    python3 scripts/docs/check_drift.py --since <sha> --paths-from <mission-dir>/mission.json

The diff is ``git diff --name-only <since>``: committed and uncommitted changes
to tracked files. ``--paths <glob>...`` and ``--paths-from <mission.json>``
(every task's ``owns``) narrow it to one feature's files, so changes other
sessions pushed meanwhile are not reported. Exit status is 0, or 1 with
``--strict`` when a page drifted. Standard library only.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DOCS_DIR = Path("docs-site/src/content/docs")
PAGE_SUFFIXES = {".md", ".mdx"}

# With --uncovered, changed files under these roots that no page covers are
# listed too: usually a new module that needs a page.
WATCHED_ROOTS = (
    "backend/app/domains/",
    "backend/app/ai/capabilities/",
    "frontend/src/pages/",
)


@dataclass
class Page:
    path: str  # repo-relative, posix
    covers: list[str] = field(default_factory=list)


@dataclass
class Drift:
    page: Page
    changed: list[str]


# --------------------------------------------------------------------------- #
# Frontmatter and globs
# --------------------------------------------------------------------------- #


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        return value[1:-1]
    return value


def parse_covers(text: str) -> list[str]:
    """The ``covers:`` list from a page's YAML frontmatter.

    Handles the two shapes pages use: a block list (``covers:`` then
    ``  - glob`` lines) and an inline list (``covers: [a, b]``). Anything else
    in the frontmatter is ignored, so no YAML library is needed.
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return []
    covers: list[str] = []
    in_covers = False
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if in_covers:
            item = re.match(r"^\s*-\s+(.*?)\s*$", line)
            if item:
                value = _unquote(item.group(1).split(" #", 1)[0])
                if value:
                    covers.append(value)
                continue
            if line.strip() == "" or line.lstrip().startswith("#"):
                continue
            in_covers = False
        match = re.match(r"^covers:\s*(.*?)\s*$", line)
        if match:
            rest = match.group(1)
            if rest.startswith("["):
                inner = rest.strip("[]")
                covers.extend(_unquote(v) for v in inner.split(",") if v.strip())
            elif rest:
                covers.append(_unquote(rest))
            else:
                in_covers = True
    return covers


@cache
def _glob_regex(pattern: str) -> re.Pattern[str]:
    """Compile a repo glob: ``**`` spans directories, ``*`` and ``?`` do not.

    An entry ending in ``/``, or naming an existing directory, means ``dir/**``.
    """
    if pattern.endswith("/"):
        pattern += "**"
    elif not any(c in pattern for c in "*?") and (REPO_ROOT / pattern).is_dir():
        pattern += "/**"
    out = []
    i = 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out) + r"\Z")


def matches(path: str, pattern: str) -> bool:
    return bool(_glob_regex(pattern.lstrip("/")).match(path))


# --------------------------------------------------------------------------- #
# Core
# --------------------------------------------------------------------------- #


def load_pages(repo_root: Path = REPO_ROOT, docs_dir: Path = DOCS_DIR) -> list[Page]:
    root = repo_root / docs_dir
    pages = []
    for path in sorted(root.rglob("*")):
        if path.suffix in PAGE_SUFFIXES and path.is_file():
            pages.append(
                Page(
                    path=path.relative_to(repo_root).as_posix(),
                    covers=parse_covers(path.read_text(encoding="utf-8")),
                )
            )
    return pages


def find_drift(pages: list[Page], changed: list[str]) -> list[Drift]:
    """Pages whose covered files are in ``changed`` while the page is not."""
    changed_set = set(changed)
    drifts = []
    for page in pages:
        if page.path in changed_set:
            continue
        hit = [f for f in changed if any(matches(f, glob) for glob in page.covers)]
        if hit:
            drifts.append(Drift(page=page, changed=hit))
    return drifts


def find_uncovered(pages: list[Page], changed: list[str]) -> list[str]:
    globs = [g for p in pages for g in p.covers]
    return [
        f for f in changed if f.startswith(WATCHED_ROOTS) and not any(matches(f, g) for g in globs)
    ]


def changed_files(since: str, repo_root: Path = REPO_ROOT) -> list[str]:
    result = subprocess.run(
        ["git", "diff", "--name-only", since],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise SystemExit(f"git diff failed for {since!r}: {result.stderr.strip()}")
    return sorted(line for line in result.stdout.splitlines() if line.strip())


def mission_owns(mission_json: Path) -> list[str]:
    """Every task's ``owns`` entries in a loop ``mission.json``."""
    try:
        mission = json.loads(Path(mission_json).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"cannot read {mission_json}: {exc}") from exc
    waves = (mission.get("plan") or {}).get("waves") or []
    return [
        glob
        for wave in waves
        for task in wave.get("tasks") or []
        for glob in task.get("owns") or []
    ]


def scope(changed: list[str], paths: list[str]) -> list[str]:
    """The changed files that match any of ``paths`` (repo globs)."""
    return [f for f in changed if any(matches(f, p) for p in paths)]


def report(drifts: list[Drift], uncovered: list[str], *, annotate: bool) -> str:
    lines = []
    for drift in drifts:
        shown = drift.changed[:8]
        more = len(drift.changed) - len(shown)
        lines.append(f"{drift.page.path}")
        lines.extend(f"    covers changed: {f}" for f in shown)
        if more:
            lines.append(f"    … and {more} more")
        if annotate:
            files = ", ".join(shown) + (f" (+{more})" if more else "")
            lines.append(
                f"::warning file={drift.page.path}::Docs may be stale: covered code changed "
                f"({files}) but this page did not."
            )
    if uncovered:
        lines.append("Changed files no docs page covers:")
        lines.extend(f"    {f}" for f in uncovered)
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--since", required=True, help="base commit, e.g. HEAD~1 or origin/main")
    parser.add_argument("--strict", action="store_true", help="exit 1 when any page drifted")
    parser.add_argument(
        "--uncovered",
        action="store_true",
        help="also list changed module files that no page covers",
    )
    parser.add_argument(
        "--paths",
        nargs="+",
        metavar="GLOB",
        help="only consider changed files matching these globs (a feature's files)",
    )
    parser.add_argument(
        "--paths-from",
        metavar="MISSION_JSON",
        help="like --paths, with every task's owns from a loop mission.json",
    )
    args = parser.parse_args(argv)

    pages = load_pages()
    changed = changed_files(args.since)
    paths = list(args.paths or [])
    if args.paths_from:
        paths += mission_owns(Path(args.paths_from))
    if args.paths is not None or args.paths_from:
        if not paths:
            raise SystemExit("--paths/--paths-from gave no paths to scope to")
        changed = scope(changed, paths)
    drifts = find_drift(pages, changed)
    uncovered = find_uncovered(pages, changed) if args.uncovered else []

    if not drifts and not uncovered:
        print(f"docs drift: none ({len(changed)} changed files since {args.since})")
        return 0
    print(f"docs drift since {args.since}: {len(drifts)} page(s) may be stale\n")
    print(report(drifts, uncovered, annotate=os.environ.get("GITHUB_ACTIONS") == "true"))
    print("\nCode wins: update these pages to match the code.")
    return 1 if args.strict and drifts else 0


if __name__ == "__main__":
    sys.exit(main())
