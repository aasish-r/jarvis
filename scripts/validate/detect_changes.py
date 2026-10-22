#!/usr/bin/env python3
"""Detect affected flows from git changes. Uses file-path heuristics with LSP enhancement."""

import json
import subprocess
import sys
from pathlib import Path

FLOWS_FILE = Path(__file__).parent / "flows.json"

# Files that affect everything
GLOBAL_IMPACT = [
    "backend/app/main.py",
    "backend/app/config.py",
    "backend/app/core/db.py",
    "backend/app/core/models.py",
    "frontend/src/App.tsx",
    "frontend/src/api/client.ts",
    "frontend/src/main.tsx",
    ".env",
    "backend/alembic/",
]


def get_changed_files(ref: str = "HEAD~1") -> list[str]:
    """Get files changed since ref."""
    try:
        result = subprocess.run(
            ["git", "diff", "--name-only", ref],
            capture_output=True,
            text=True,
            check=True,
        )
        return [f for f in result.stdout.strip().splitlines() if f]
    except subprocess.CalledProcessError:
        # Fallback: uncommitted changes
        result = subprocess.run(
            ["git", "diff", "--name-only"],
            capture_output=True,
            text=True,
        )
        staged = subprocess.run(
            ["git", "diff", "--name-only", "--cached"],
            capture_output=True,
            text=True,
        )
        return list(
            set(result.stdout.strip().splitlines() + staged.stdout.strip().splitlines())
        )


def is_global_impact(filepath: str) -> bool:
    """Check if file change affects all flows."""
    for pattern in GLOBAL_IMPACT:
        if filepath.startswith(pattern) or filepath == pattern:
            return True
    return False


def match_flows(changed_files: list[str], flows: dict) -> dict[str, list[str]]:
    """Match changed files to affected flows. Returns {flow_name: [reasons]}."""
    affected = {}

    for filepath in changed_files:
        if is_global_impact(filepath):
            # Global change affects all flows
            for flow_name in flows:
                if flow_name == "_meta":
                    continue
                affected.setdefault(flow_name, []).append(f"global: {filepath}")
            continue

        for flow_name, flow_def in flows.items():
            if flow_name == "_meta":
                continue
            for flow_path in flow_def.get("files", []):
                if filepath.startswith(flow_path):
                    affected.setdefault(flow_name, []).append(filepath)
                    break

    return affected


def get_lsp_references(filepath: str, function_name: str) -> list[str]:
    """Use LSP to find references to a function. Returns list of file paths that reference it.

    This is a placeholder for LSP integration - in practice, the /validate skill
    uses an editor LSP tool to trace call hierarchies.
    """
    # grep-based fallback for when LSP is not available
    try:
        result = subprocess.run(
            ["grep", "-rl", function_name, "backend/", "frontend/src/"],
            capture_output=True,
            text=True,
            cwd=Path(__file__).resolve().parents[2],
        )
        return [f for f in result.stdout.strip().splitlines() if f != filepath]
    except subprocess.CalledProcessError:
        return []


def main():
    import argparse

    parser = argparse.ArgumentParser(
        description="Detect affected validation flows from git changes"
    )
    parser.add_argument(
        "--ref", default="HEAD~1", help="Git ref to diff against (default: HEAD~1)"
    )
    parser.add_argument(
        "--files", nargs="*", help="Explicit file list (overrides git diff)"
    )
    parser.add_argument("--all", action="store_true", help="Validate all flows")
    parser.add_argument("--json", action="store_true", help="Output as JSON")
    args = parser.parse_args()

    flows = json.loads(FLOWS_FILE.read_text())

    if args.all:
        affected = {k: ["--all flag"] for k in flows if k != "_meta"}
    elif args.files:
        affected = match_flows(args.files, flows)
    else:
        changed_files = get_changed_files(args.ref)
        if not changed_files:
            print("No changes detected.", file=sys.stderr)
            sys.exit(0)
        affected = match_flows(changed_files, flows)

    if args.json:
        print(
            json.dumps(
                {"affected_flows": list(affected.keys()), "details": affected}, indent=2
            )
        )
    else:
        if not affected:
            print("No flows affected by current changes.")
        else:
            print(f"Affected flows ({len(affected)}):")
            for flow_name, reasons in affected.items():
                print(f"  • {flow_name}")
                for reason in reasons[:3]:
                    print(f"      ↳ {reason}")
                if len(reasons) > 3:
                    print(f"      ↳ ... and {len(reasons) - 3} more")


if __name__ == "__main__":
    main()
