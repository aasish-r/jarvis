---
description: "Validate affected flows after code changes. Runs API, UI (browser), and state (DB/log) checks."
---

# /validate — Post-Change Validation

Validate that user-facing flows still work correctly after code changes.

## Usage

- `/validate` — Auto-detect affected flows from git diff, validate locally
- `/validate --prod` — Validate against production (jarvis-assist.help)
- `/validate --flows tasks,nutrition` — Validate specific flows only
- `/validate --all` — Validate all flows (slow but thorough)

## Process

### 1. Determine Target Environment

Parse the user's argument:
- Default or no flag: **local** (http://localhost:8000 for API, http://localhost:5173 for UI)
- `--prod`: **production** (https://jarvis-assist.help for both)

Verify the target is reachable:
```bash
curl -sf {base_url}/api/health > /dev/null
```
If not reachable, tell the user to start the dev server (`make dev`) and stop.

### 2. Detect Affected Flows

Run change detection:
```bash
python scripts/validate/detect_changes.py --json
```

If `--flows` was specified, use those instead of auto-detection.

**LSP Enhancement**: For each changed Python file, use the LSP tool to find references:
1. Identify modified functions from `git diff`
2. Use `LSP` tool with `textDocument/references` to trace callers up to router-level
3. Map router endpoints to flows via `scripts/validate/flows.json`

If LSP is unavailable or times out, fall back to the file-path heuristic results from detect_changes.py.

### 3. Get Auth Token

```bash
python scripts/validate/auth.py {--prod if prod target}
```

Store the token for use in API and UI validation.

### 4. Record Validation Start Time

Note the current time — used later to filter logs to only the validation window:
```bash
date +%H:%M:%S
```

### 5. Dispatch Validation Subagents

For each affected flow, dispatch up to 3 parallel subagents (using the Agent tool with `subagent_type: "general-purpose"`):

#### API Validation Agent

**Prompt template** (fill in {flow}, {endpoints}, {checks}, {token}, {base_url}):

> You are validating the **{flow}** flow's API endpoints.
> 
> Base URL: {base_url}
> Auth token: {token}
> 
> Run these checks:
> {checks.api — expanded into specific curl commands}
>
> For each endpoint in {endpoints}:
> 1. Make the request with appropriate method and payload
> 2. Assert status code is expected (200/201 for success, proper error codes for edge cases)
> 3. Assert response body has expected shape (check key fields exist)
> 4. For mutations: verify the created/updated record appears in subsequent GET
>
> If a check fails, report: endpoint, expected vs actual status, response body snippet.
> If all pass, report: "{flow}: {n} API checks passed"
>
> Use Bash with curl for all requests. Always include:
> -H "Authorization: Bearer {token}" -H "Content-Type: application/json"

#### UI Validation Agent

**Prompt template** (fill in {flow}, {ui_paths}, {checks}, {base_url}):

> You are validating the **{flow}** flow's UI using chrome-devtools MCP.
>
> Target: {base_url} (browser already open with remote debugging)
>
> Steps:
> 1. Create a new page: `mcp__chrome-devtools__new_page`
> 2. Navigate to login page, fill credentials (from scripts/validate/auth.py --print-creds), submit
> 3. Navigate to each path in {ui_paths}
> 4. For each page:
>    a. Wait for main content to load (`mcp__chrome-devtools__wait_for` with a key selector)
>    b. Check `mcp__chrome-devtools__list_console_messages` for errors
>    c. Check `mcp__chrome-devtools__list_network_requests` for failed API calls (4xx/5xx)
>    d. Take a screenshot for evidence
>    e. Perform key interactions from {checks.ui}
> 5. Close the page when done: `mcp__chrome-devtools__close_page`
>
> Report format:
> - PASS: "{flow} UI: all {n} checks passed" 
> - FAIL: "{flow} UI FAILED: {check_name} — {what went wrong}" + screenshot path
>
> IMPORTANT: If chrome-devtools MCP is not available or connection fails, skip UI checks
> and report "SKIPPED: chrome-devtools not connected"

#### State Validation Agent  

**Prompt template** (fill in {flow}, {checks}, {start_time}):

> You are validating the **{flow}** flow's backend state (database + logs).
>
> Run AFTER API and UI agents complete (their actions should have produced state).
>
> Database checks:
> ```bash
> python scripts/validate/db.py {relevant_table} --user-email aasish@test.com --limit 5
> ```
> Verify: expected records exist, fields have reasonable values, timestamps are recent.
>
> Log checks:
> ```bash
> python scripts/validate/logs.py --since {elapsed_time} --errors-only --json
> ```
> Verify: no ERROR or CRITICAL entries during the validation window.
> If errors found, include the log lines in your report.
>
> Report format:
> - PASS: "{flow} state: DB ok, logs clean"
> - FAIL: "{flow} state FAILED: {what's wrong}" + relevant DB rows or log lines

### 6. Collect Results and Report

After all subagents complete, produce a summary:

**On all-pass:**
```
Validated {n} flows ({flow_names}) — all passing
  - {api_count} API assertions passed
  - {ui_count} UI pages verified  
  - 0 errors in logs since validation start
```

**On failure:**
```
{pass_count}/{total} flows passing, {fail_count} FAILED

FAILED: {flow}.{check}
  {failure_details from subagent}

PASSED: {other_flows}
```

### 7. Cleanup

- Close any browser pages opened during validation
- No test data cleanup needed (dedicated test user)

## Configuration

The skill reads from:
- `scripts/validate/flows.json` — flow registry
- `.env.test.local` — test credentials
- `data/logs/jarvis.log` — application logs

## Prerequisites

- Dev server running (`make dev`) for local validation
- Chrome open with `--remote-debugging-port=9222` for UI checks (optional — UI checks skip gracefully)
- `.env.test.local` must have valid test user credentials
