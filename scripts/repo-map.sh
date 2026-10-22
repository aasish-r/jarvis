#!/usr/bin/env bash
# Read-only orientation map for the repo. Run via `make map` or directly.
#
# Prints, with section headers:
#   1. line counts for the top-level docs agents are expected to read
#   2. the largest files in the main source trees
#   3. the files with the most churn over the last 4 months
#   4. the ADR index
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

TREES=(backend/app backend/tests frontend/src)

section() {
  printf '\n== %s ==\n' "$1"
}

section "Docs (line counts)"
wc -l AGENTS.md GLOSSARY.md docs/architecture.md docs/agents/*.md

section "Largest files (top 30 by line count: ${TREES[*]})"
find "${TREES[@]}" -type f \
  -not -path '*/__pycache__/*' \
  -not -path '*/node_modules/*' \
  -print0 \
  | xargs -0 wc -l \
  | grep -v '[[:space:]]total$' \
  | sort -rn \
  | awk 'NR <= 30'

section "Churn (top 40 files changed in the last 4 months: ${TREES[*]})"
git log --since='4 months ago' --name-only --pretty=format: -- "${TREES[@]}" \
  | sed '/^$/d' \
  | sort \
  | uniq -c \
  | sort -rn \
  | awk 'NR <= 40'

section "ADRs (docs/adr)"
ls docs/adr
