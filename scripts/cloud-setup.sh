#!/usr/bin/env bash
# Install everything a Claude Code cloud session needs to run the backend and
# frontend tests, lint and typecheck (make test-backend / test-frontend / lint /
# typecheck) and, for e2e, Playwright Chromium. Wired as a SessionStart hook in .claude/settings.json; see
# docs/agents/cloud-sessions.md.
#
# - Runs only in cloud sessions (CLAUDE_CODE_REMOTE=true); local sessions,
#   including Windows, exit immediately. Force a run with CLAUDE_CODE_REMOTE=true.
# - Idempotent and fast on re-runs: each install is skipped while the files that
#   decide it are unchanged (hash files live inside .venv / node_modules, which
#   git ignores, so they vanish with the packages).
# - Pins the toolchain the repo expects: Python 3.12 (.python-version) via uv,
#   Node 24 (.nvmrc), and persists it for the session via $CLAUDE_ENV_FILE.
set -euo pipefail

if [ "${CLAUDE_CODE_REMOTE:-}" != "true" ]; then
  exit 0
fi

ROOT="${CLAUDE_PROJECT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
cd "$ROOT"

log() { echo "[cloud-setup] $*" >&2; }
persist() { if [ -n "${CLAUDE_ENV_FILE:-}" ]; then echo "$1" >>"$CLAUDE_ENV_FILE"; fi; }

PY_VERSION="$(tr -d '[:space:]' <.python-version)"
NODE_MAJOR="$(tr -d '[:space:]v' <.nvmrc)"

# ── Node (pinned major from .nvmrc) ──────────────────────────────────────────
node_major() { node -p 'process.versions.node.split(".")[0]' 2>/dev/null || echo none; }
if [ "$(node_major)" != "$NODE_MAJOR" ]; then
  if [ -x "/opt/node${NODE_MAJOR}/bin/node" ]; then
    export PATH="/opt/node${NODE_MAJOR}/bin:$PATH"
  else
    nvm_sh=""
    for d in "${NVM_DIR:-}" "$HOME/.nvm" /opt/nvm; do
      if [ -n "$d" ] && [ -s "$d/nvm.sh" ]; then nvm_sh="$d/nvm.sh"; break; fi
    done
    if [ -z "$nvm_sh" ]; then
      log "Node $NODE_MAJOR not found and no nvm available"; exit 1
    fi
    # nvm.sh is not written for `set -u`.
    set +u
    # shellcheck disable=SC1090
    . "$nvm_sh"
    nvm install "$NODE_MAJOR" >/dev/null
    export PATH="$(dirname "$(nvm which "$NODE_MAJOR")"):$PATH"
    set -u
  fi
fi
log "node $(node --version), npm $(npm --version)"
persist "export PATH=\"$(dirname "$(command -v node)"):\$PATH\""

# ── uv + Python (pinned by .python-version) ──────────────────────────────────
if ! command -v uv >/dev/null 2>&1; then
  log "installing uv"
  python3 -m pip install --quiet --user uv
  export PATH="$HOME/.local/bin:$PATH"
  persist "export PATH=\"\$HOME/.local/bin:\$PATH\""
fi
# CI pins UV_PYTHON the same way: never let uv pick a newer system interpreter.
export UV_PYTHON="$PY_VERSION"
persist "export UV_PYTHON=$PY_VERSION"
if ! uv python find "$PY_VERSION" >/dev/null 2>&1; then
  log "installing Python $PY_VERSION via uv"
  uv python install "$PY_VERSION"
fi

# ── Backend deps (backend/.venv) ─────────────────────────────────────────────
hashes=backend/.venv/.cloud-setup.sha256
if ! sha256sum --check --status "$hashes" 2>/dev/null; then
  rm -f "$hashes"
  log "uv sync (backend)"
  # --frozen: install exactly uv.lock, never rewrite it (as CI does).
  (cd backend && uv sync --extra dev --frozen)
  sha256sum scripts/cloud-setup.sh .python-version backend/pyproject.toml backend/uv.lock >"$hashes"
else
  log "backend deps up to date"
fi

# ── Frontend deps (frontend/node_modules) ────────────────────────────────────
hashes=frontend/node_modules/.cloud-setup.sha256
if ! sha256sum --check --status "$hashes" 2>/dev/null; then
  log "npm ci (frontend)"
  # npm ci installs exactly package-lock.json and never rewrites it, so parallel
  # agents don't commit lockfile churn. It wipes node_modules (and the hash).
  (cd frontend && npm ci --no-audit --no-fund --loglevel=error)
  sha256sum scripts/cloud-setup.sh .nvmrc frontend/package.json frontend/package-lock.json >"$hashes"
else
  log "frontend deps up to date"
fi

# ── Playwright Chromium (journey specs + tester exploration) ─────────────────
# Needs cdn.playwright.dev / playwright.download.prss.microsoft.com on the
# environment's network allowlist (docs/agents/cloud-sessions.md). A blocked
# download only warns: tests, lint and typecheck don't need the browser.
pw_version="$(cd frontend && node -p 'require("@playwright/test/package.json").version' 2>/dev/null || echo none)"
pw_stamp="frontend/node_modules/.cloud-setup.playwright"
if [ "$pw_version" != "none" ] && [ "$(cat "$pw_stamp" 2>/dev/null)" != "$pw_version" ]; then
  log "installing Chromium for Playwright $pw_version"
  if (cd frontend && { npx playwright install --with-deps chromium || npx playwright install chromium; }) >&2; then
    echo "$pw_version" >"$pw_stamp"
  else
    log "WARNING: Chromium download failed (network allowlist?); e2e unavailable in this session"
  fi
fi

# ── Git pre-commit hooks (same as `make setup`) ──────────────────────────────
precommit_hook="$(git rev-parse --git-path hooks/pre-commit)"
if ! grep -qs "pre-commit" "$precommit_hook"; then
  log "installing pre-commit git hook"
  (cd backend && uv run pre-commit install && uv run pre-commit install-hooks)
fi

log "ready: make test-backend | make test-frontend | make lint | make typecheck | make e2e-staging"
