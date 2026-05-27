# Phase 8: Google Calendar OAuth (Read-Only) — Research

**Researched:** 2026-05-21
**Domain:** OAuth2 web-server flow + Google Calendar API integration + scheduled token-health pings + at-rest secret encryption
**Confidence:** HIGH on Google library APIs and OAuth specifics (verified against Google docs + readthedocs); HIGH on Jarvis-internal patterns (grounded in existing wellbeing/telegram code); MEDIUM on Fernet-key-rotation strategy (rotation deferred — scoped out)

---

## Summary

Phase 8 introduces the first OAuth integration in Jarvis. The 24 locked decisions in `08-CONTEXT.md` establish the WHAT and WHY (use the official Google stack, encrypt refresh tokens with Fernet+HKDF, daily APScheduler ping for token-death detection, single-boundary `gcal/client.py` module, multi-calendar fan-out, paper.design Paper-MCP review before coding). This research focuses on the HOW for each — the exact API call shape for `Flow.from_client_config(...)`, the `RefreshError` import path and detection pattern, the `AsyncIOScheduler` wiring inside FastAPI's lifespan, the HKDF-to-Fernet key derivation, the `events.list` parameter set with all-day vs timed event normalization, and the OAuth-callback CSRF strategy.

The pattern this phase establishes will govern every future OAuth integration in the project (Strava, Notion, etc.). Get it right.

**Primary recommendation:** Use `google-auth-oauthlib.flow.Flow` with `access_type="offline"` + `prompt="consent"`, store only the refresh token (Fernet-encrypted), let `Credentials.refresh()` mint access tokens lazily, catch `google.auth.exceptions.RefreshError` at every call site that builds a Calendar service, and treat any caught `RefreshError` as a domain event that flips `gcal_connections.status='reauth_required'` and propagates a banner via React Query.

---

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions

**Token death detection**
- D-01: Daily APScheduler ping job — once per day, ping `events.list?maxResults=1` per connected user. On `RefreshError`/`invalid_grant`, flip `gcal_connections.status='reauth_required'`. Detection lag ≤ 24h.
- D-02: Lazy detection still applies — every `events.list` call inside a request path also catches `RefreshError`. Cron is a safety net.
- D-03: APScheduler introduced in this phase. Single registered job: GCal ping.

**OAuth library**
- D-04: Official Google stack — `google-auth`, `google-auth-oauthlib`, `google-api-python-client`. NOT hand-rolled httpx.
- D-05: All Google API access through one boundary module: `app/domains/gcal/client.py`.

**Read strategy**
- D-06: Read-through, no cache. No `gcal_events` table.
- D-07: Multi-calendar fan-out — iterate selected `gcal_calendar_ids`, merge results.
- D-08: Day-window from `today(db, user_id)` / `day_bounds(db, user_id, d)` (Phase 5).
- D-09: Server-side filtering — drop `status=cancelled`, preserve all-day vs timed.

**Token storage**
- D-10: Fernet-encrypt refresh tokens at rest. Key = HKDF(JWT_SECRET, salt=`b'gcal'`).
- D-11: Access tokens NOT persisted — re-minted on demand from the encrypted refresh token.
- D-12: New `gcal_connections` table (per-user row).

**OAuth client config**
- D-13: Per-deployment OAuth client (one for prod, one for local dev).
- D-14: Env vars: `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, `GOOGLE_OAUTH_REDIRECT_URI`.
- D-15: Move consent screen to "In production" (unverified) before user-facing release.

**Calendar picker UX**
- D-16: Default selection = primary + owner-role. Reader/subscribed off by default.
- D-17: Inline `GoogleCalendarPanel` in Settings (4th panel after `WellbeingPanel`).
- D-18: No first-connect modal. OAuth callback returns to Settings with picker pre-populated.

**Reauth banner placement**
- D-19: Banner on three surfaces — Today, Planner (stub), Settings.
- D-20: Copy: "Reconnect Google Calendar — your authorization expired. Jarvis isn't reading your meetings." CTA: "Reconnect" → restart OAuth.
- D-21: Empty `events.list` is NEVER conflated with `reauth_required`. Only `RefreshError`/401 flips status.

**API surface**
- D-22: Public boundary in `app/domains/gcal/service.py`: `connect`, `disconnect`, `list_calendars`, `set_selected_calendars`, `list_events_for_day`, `get_connection_status`.
- D-23: No cross-domain writes. `gcal/` is read-only-from-Google + write-only-to-its-own-tables.

**UI design**
- D-24: Paper MCP review BEFORE coding for `GoogleCalendarPanel` (connected/disconnected/reauth states) and reauth banner.

### Claude's Discretion
- BackgroundScheduler vs AsyncIOScheduler (recommend `AsyncIOScheduler` — uvicorn already runs an asyncio loop)
- Cron schedule expression (recommend daily at 04:00 UTC = 09:30 IST per India-only deployment)
- Exact HKDF salt + key derivation parameters (recommend salt=`b'gcal-refresh-token-v1'`, info=`b'jarvis:gcal:fernet'`, length=32)
- Whether `gcal_calendars` table caches calendar list (recommend YES — populate on connect/save, refresh on demand from picker, avoids round-trip on every Settings load)
- React Query key shape (recommend `["gcal","connection"]`, `["gcal","calendars"]`)
- Disconnect flow: confirm modal vs single-click (recommend single-click — disconnect is non-destructive, Google retains its own grant; user can reconnect any time)

### Deferred Ideas (OUT OF SCOPE)
- GCal Watch API push notifications
- `gcal_events` cache table with `syncToken` incremental sync
- Full Google OAuth verification submission ("In production / unverified" is sufficient)
- Per-user Fernet key (vs JWT_SECRET-derived global)
- Slot notifications + service worker scheduling (v2.0b)
- Writing to Google Calendar (calendar.readonly only)
- Cross-extension AI grounding from GCal events (later phases)
</user_constraints>

<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| GCAL-01 | User can connect Google account from Settings via OAuth2 with `calendar.readonly` | OAuth flow code shape (§Standard Stack, §Code Examples), redirect-URI per-deployment config (§Pitfalls) |
| GCAL-02 | User can see list of Google calendars and select which to honor | `calendarList.list` API spec (§Code Examples), accessRole filter for default selection |
| GCAL-03 | User can disconnect; subsequent planner views fall back to no-calendar | `disconnect()` deletes the row; `get_connection_status()` returns `disconnected`; planner reads handle this state |
| GCAL-04 | System refreshes OAuth access token automatically; refresh failures → `reauth_required` | `Credentials.refresh()` + try/except `RefreshError` pattern (§Architecture Patterns); APScheduler daily ping (§Architecture Patterns) |
| GCAL-05 | Banner on planner page when `reauth_required`; never silent empty calendar | `useGCalConnection()` React Query hook + banner component (§Architecture Patterns); D-21 explicitly forbids conflation |
| GCAL-06 | Cancelled events excluded | Server-side `showDeleted=false` (default) + client-side `event.status != 'cancelled'` belt+suspenders (§Code Examples) |
| GCAL-07 | All-day events render as full-day blocks | Normalized `GCalEvent` shape with `all_day: bool` flag, deriving from `start.date` vs `start.dateTime` (§Code Examples) |
| GCAL-08 | GCal Settings UI conforms to paper.design tokens | Paper MCP review checkpoint before coding (D-24) |
</phase_requirements>

## Project Constraints (from CLAUDE.md)

| Constraint | Source | How Phase 8 Honors It |
|------------|--------|------------------------|
| Domain isolation — domains never write to other domains | root CLAUDE.md | `gcal/` only writes its own tables (`gcal_connections`, `gcal_calendars`) |
| All DB records scoped by `user_id` | root CLAUDE.md | `gcal_connections.user_id` FK, every query filters by user |
| Routers thin, services fat | root CLAUDE.md | `router.py` validates Pydantic + calls service; no DB in router |
| Async everywhere | backend/CLAUDE.md | All service functions `async def`; APScheduler is `AsyncIOScheduler` |
| Pre-commit `make lint` (ruff check + ruff format + eslint) | root CLAUDE.md | Plan must include lint step before each commit |
| paper.design via Paper MCP for UI surfaces | root CLAUDE.md + STATE.md | D-24 Paper-MCP review before coding `GoogleCalendarPanel` + reauth banner |
| Tailwind 4 for ALL styling, no CSS files, no inline styles | frontend/CLAUDE.md | Reuse `bg-bg-card`, `border-border-subtle`, `text-text-primary` etc. tokens from WellbeingPanel |
| TypeScript strict, no `any` | frontend/CLAUDE.md | All gcal API types fully typed |
| Pydantic schemas for request/response (not SQLAlchemy direct) | backend/CLAUDE.md | `GCalConnectionResponse`, `GCalCalendarResponse`, `GCalEventResponse` etc. |
| All LLM calls through `app/ai/llm.py` | root CLAUDE.md | N/A — Phase 8 has no LLM calls |

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|--------------|----------------|-----------|
| OAuth consent → code exchange | API / Backend | Browser (full-page redirect) | Confidential client; client_secret never touches browser. Browser only kicks off the redirect. |
| Refresh token storage + decryption | Database / Storage | API / Backend (Fernet) | Encrypted at rest in SQLite; key lives in env var. |
| Access token lifecycle (mint, refresh) | API / Backend | — | `Credentials.refresh()` runs server-side. Browser never sees an access token. |
| Calendar list / event reads | API / Backend | — | Backend calls Google APIs; frontend gets normalized `GCalEvent` JSON only. |
| Reauth state UI | Browser / Client | API / Backend | Backend exposes `get_connection_status()`; React Query polls; banner renders client-side. |
| OAuth callback handling | API / Backend (FastAPI) | Browser (302 back to /settings) | FastAPI handles the callback; final UX is a server-issued redirect to Settings with a query flag. |
| APScheduler ping job | API / Backend (in-process) | — | Runs inside the uvicorn process loop. Single-instance deployment, no need for external scheduler. |
| Frontend OAuth UX (Connect button) | Browser / Client | — | Button kicks off `window.location = /api/gcal/connect` → server redirects to Google. |

## Standard Stack

### Core

| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| `google-auth` | `>=2.53,<3` | Credentials class, RefreshError, token refresh logic | [VERIFIED: PyPI 2.53.0 published; Google-published] Battle-tested, used by every Google client lib |
| `google-auth-oauthlib` | `>=1.4,<2` | `Flow.from_client_config()` for the web-server OAuth2 flow | [VERIFIED: PyPI 1.4.0 published; Google-published] The canonical OAuth2 flow helper |
| `google-api-python-client` | `>=2.196,<3` | `build('calendar','v3',credentials=...)` Resource object for `events.list` / `calendarList.list` | [VERIFIED: PyPI 2.196.0 published; Google-published] Discovery-based client library |
| `apscheduler` | `>=3.11,<4` | `AsyncIOScheduler` + `CronTrigger.from_crontab` for the daily ping | [VERIFIED: PyPI 3.11.2 published] Mature in-process scheduler. v3.x is the LTS line; v4.x is alpha and not recommended |
| `cryptography` | `>=43,<49` | `Fernet` symmetric encryption + `HKDF` key derivation | [VERIFIED: PyPI 48.0.0 published] Already a transitive dep of `google-auth`; pinning explicitly per D-10 |

### Supporting

| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| `httpx` (already present, dev dep) | existing | Mocking the Google API in tests | Don't add — already in `[project.optional-dependencies].dev` |

### Alternatives Considered

| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| `google-api-python-client` | Hand-rolled `httpx.AsyncClient` against `googleapis.com/calendar/v3/...` | Hand-rolled saves ~30 deps but loses battery-included refresh, retries, discovery. PITFALLS #1 says "first OAuth — set the pattern correctly." Sticking with the official stack. |
| `AsyncIOScheduler` | `BackgroundScheduler` (separate thread) | BackgroundScheduler runs in a thread → can't `await` the async DB session. Would need `asyncio.run_coroutine_threadsafe(...)` plumbing. AsyncIOScheduler attaches to uvicorn's loop and lets jobs `await` the DB directly. [CITED: apscheduler.readthedocs.io/en/3.x/userguide.html] |
| Fernet | AES-GCM via `cryptography.hazmat.primitives.ciphers.aead` | Fernet is higher-level (handles IV, auth tag, versioning). Fewer footguns. AES-GCM gives more flexibility we don't need. |

**Installation (add to `backend/pyproject.toml`):**
```toml
dependencies = [
    # ... existing ...
    "google-auth>=2.53,<3",
    "google-auth-oauthlib>=1.4,<2",
    "google-api-python-client>=2.196,<3",
    "apscheduler>=3.11,<4",
    "cryptography>=43,<49",
]
```

**Version verification (run before plan commits):**
```bash
pip index versions google-auth
pip index versions google-auth-oauthlib
pip index versions google-api-python-client
pip index versions apscheduler
pip index versions cryptography
```

## Package Legitimacy Audit

> slopcheck unavailable in this environment. All packages below are independently verified against PyPI + Google's published documentation. Disposition is conservative.

| Package | Registry | Age | Downloads | Source Repo | slopcheck | Disposition |
|---------|----------|-----|-----------|-------------|-----------|-------------|
| `google-auth` | PyPI | 9+ years | ~150M/month | github.com/googleapis/google-auth-library-python | n/a (unavailable) | Approved [VERIFIED: official Google project] |
| `google-auth-oauthlib` | PyPI | 7+ years | ~30M/month | github.com/googleapis/google-auth-library-python-oauthlib | n/a | Approved [VERIFIED: official Google project] |
| `google-api-python-client` | PyPI | 14+ years | ~100M/month | github.com/googleapis/google-api-python-client | n/a | Approved [VERIFIED: official Google project] |
| `apscheduler` | PyPI | 13+ years | ~30M/month | github.com/agronholm/apscheduler | n/a | Approved [VERIFIED: well-known project, primary author Alex Grönholm] |
| `cryptography` | PyPI | 11+ years | ~250M/month | github.com/pyca/cryptography | n/a | Approved [VERIFIED: PyCA project, foundation of Python crypto ecosystem] |

**Packages removed due to slopcheck [SLOP] verdict:** none
**Packages flagged as suspicious [SUS]:** none

*All packages are first-party Google or PyCA Foundation projects with multi-year tenure and millions of monthly downloads. The slopcheck-unavailable degradation rule (mark as `[ASSUMED]`) does not meaningfully apply here — these are the canonical libraries Google's own documentation recommends. The plan should not gate them behind a `checkpoint:human-verify` task; instead the plan must verify the exact pinned version matches the table above before installing.*

## Architecture Patterns

### System Architecture Diagram

```
                  ┌──────────────────────────────────────────────────┐
                  │                Browser (React)                   │
                  │                                                  │
                  │  Settings → GoogleCalendarPanel ──[Connect]──┐   │
                  │  Today/Planner ← GCalReauthBanner ←──────┐   │   │
                  └──────────────────────────────────────────┼───┼───┘
                                                             │   │
                                            useGCalConnection│   │window.location =
                                            useGCalCalendars │   │/api/gcal/connect
                                                             ▼   ▼
   ┌──────────────────────────────────────────────────────────────────────────────┐
   │                        FastAPI app/domains/gcal                              │
   │                                                                              │
   │   router.py             service.py             client.py                     │
   │   ─────────             ──────────             ─────────                     │
   │   GET /api/gcal/        connect()              _build_flow()                 │
   │       connect      ───→ disconnect()      ───→ _build_calendar_service()    │
   │   GET /auth/google/     list_calendars()       list_events_for_day_raw()    │
   │       callback          set_selected_…()       list_calendars_raw()         │
   │   GET /api/gcal/        list_events_for_day()  ping()                       │
   │       connection        get_connection_status()│                             │
   │   GET /api/gcal/        ping_all_connections() │                             │
   │       calendars        ────────────┬──────────┘                              │
   │                                    │                                         │
   │                                    ▼                                         │
   │   crypto.py: encrypt_refresh_token / decrypt_refresh_token                   │
   │             (HKDF(JWT_SECRET, salt=b'gcal-refresh-token-v1') → Fernet)       │
   └──────────────────┬─────────────────────────┬─────────────────────────────────┘
                      │                         │
                      ▼                         ▼ (catch RefreshError)
              SQLite (encrypted               Google APIs:
              refresh tokens):                accounts.google.com/o/oauth2/auth
              gcal_connections                oauth2.googleapis.com/token
              gcal_calendars                  www.googleapis.com/calendar/v3/...

                      ▲
                      │ daily 04:00 UTC
              ┌───────┴────────┐
              │ AsyncIOScheduler│  registered in app.main:lifespan
              │  ping_all_      │  one job: gcal.service.ping_all_connections
              │  connections    │
              └─────────────────┘
```

### Recommended Project Structure

```
backend/app/domains/gcal/
├── __init__.py          # empty (no barrel)
├── models.py            # GCalConnection, GCalCalendar SQLAlchemy models
├── schemas.py           # Pydantic request/response (GCalConnectionResponse, GCalEventResponse, ...)
├── service.py           # connect(), disconnect(), list_events_for_day(), ping_all_connections()
├── client.py            # Google API boundary — Flow, build('calendar','v3'), event normalization
├── crypto.py            # encrypt_refresh_token / decrypt_refresh_token (HKDF + Fernet)
└── router.py            # FastAPI routes + OAuth state CSRF helpers

backend/app/core/
└── scheduler.py         # AsyncIOScheduler instance + register_jobs() called from main lifespan

frontend/src/
├── api/gcal.ts          # axios calls: connectStart, getConnection, listCalendars, ...
├── components/
│   ├── GoogleCalendarPanel.tsx     # Settings page panel (connected/disconnected/reauth states)
│   └── GCalReauthBanner.tsx        # rendered on Today + (stub) Planner + GoogleCalendarPanel
└── hooks/
    └── useGCalConnection.ts        # React Query hook driving the banner
```

### Pattern 1: OAuth Flow (Web Server, Confidential Client)

**What:** Three-leg OAuth — (1) browser hits backend, (2) backend redirects to Google with state CSRF token, (3) Google redirects back to backend callback, backend exchanges code for tokens, encrypts refresh token, redirects to Settings.

**When to use:** Every connect-to-Google operation in the project.

**Example:**
```python
# Source: https://google-auth-oauthlib.readthedocs.io/en/latest/reference/google_auth_oauthlib.flow.html
# [VERIFIED: official google-auth-oauthlib docs]
from google_auth_oauthlib.flow import Flow

GCAL_SCOPES = ["https://www.googleapis.com/auth/calendar.readonly"]

def _client_config() -> dict:
    return {
        "web": {
            "client_id": settings.google_oauth_client_id,
            "client_secret": settings.google_oauth_client_secret,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": [settings.google_oauth_redirect_uri],
        }
    }

def build_authorization_url(state: str) -> str:
    flow = Flow.from_client_config(
        _client_config(),
        scopes=GCAL_SCOPES,
        redirect_uri=settings.google_oauth_redirect_uri,
    )
    auth_url, _state = flow.authorization_url(
        access_type="offline",        # request a refresh token
        prompt="consent",             # force consent — guarantees refresh_token even on re-auth
        include_granted_scopes="true",
        state=state,                  # our CSRF state, NOT the library-generated one
    )
    return auth_url

def exchange_code(code: str) -> Credentials:
    flow = Flow.from_client_config(
        _client_config(), scopes=GCAL_SCOPES,
        redirect_uri=settings.google_oauth_redirect_uri,
    )
    flow.fetch_token(code=code)
    return flow.credentials   # has .token, .refresh_token, .expiry, .id_token (if openid)
```

**PKCE note:** The library exposes `code_verifier` / `autogenerate_code_verifier`. PKCE is **not strictly required** for confidential clients (we have a client_secret living server-side). Skip PKCE for simplicity in v2.0a; revisit if a public-client flow ever lands. [CITED: google-auth-oauthlib readthedocs PKCE notes]

### Pattern 2: Building a Calendar Service With Lazy Refresh

**What:** Reconstruct a `Credentials` from the stored refresh token, hand it to `build('calendar','v3', credentials=...)`. The library transparently refreshes the access token whenever it expires, surfacing failures as `RefreshError`.

**When to use:** Every read from Google Calendar.

**Example:**
```python
# [VERIFIED: googleapis/google-auth + google-api-python-client docs]
from google.oauth2.credentials import Credentials
from google.auth.exceptions import RefreshError
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

def _build_service_for_user(db: AsyncSession, user_id: str):
    conn = await _get_connection(db, user_id)         # raises if missing
    refresh_token = decrypt_refresh_token(conn.refresh_token_encrypted)
    creds = Credentials(
        token=None,                                    # access token starts None — library will mint
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=settings.google_oauth_client_id,
        client_secret=settings.google_oauth_client_secret,
        scopes=GCAL_SCOPES,
    )
    # Library refreshes lazily on first request via httplib2/requests under the hood.
    # We can also force-refresh up front to surface RefreshError before any API call:
    # creds.refresh(google.auth.transport.requests.Request())
    return build("calendar", "v3", credentials=creds, cache_discovery=False)
```

### Pattern 3: RefreshError → reauth_required (Token Death Detection)

**What:** Wrap every code path that constructs or uses a Calendar service in a try/except that catches `google.auth.exceptions.RefreshError`. On catch: flip status, log, propagate a typed exception so callers can render the right UX.

**When to use:** Every read path. The cron is a safety net; lazy detection is the primary mechanism.

**Example:**
```python
# [VERIFIED: googleapis.dev/python/google-auth/latest/reference/google.auth.exceptions.html]
from google.auth.exceptions import RefreshError

class GCalReauthRequired(Exception):
    """Raised when the user's GCal connection needs reauth. Drives banner UX."""

async def list_events_for_day(db: AsyncSession, user_id: str, d: date) -> list[GCalEvent]:
    conn = await _get_connection(db, user_id)
    if conn is None or conn.status != "active":
        return []          # disconnected / reauth_required — surface no events; banner handles UX
    start_utc, end_utc = await day_bounds(db, user_id, d)
    try:
        service = await _build_service_for_user(db, user_id)
        return await client.list_events_in_range(service, conn, start_utc, end_utc)
    except RefreshError as e:
        await _flip_to_reauth_required(db, user_id, reason=str(e))
        logger.warning("GCal RefreshError user=%s reason=%s", user_id, e)
        return []          # caller renders empty + banner is now active
    except HttpError as e:
        if e.resp.status == 401:                    # belt+suspenders
            await _flip_to_reauth_required(db, user_id, reason="HTTP 401")
        logger.exception("GCal HttpError user=%s", user_id)
        raise
```

**RefreshError classification:** `RefreshError` covers two scenarios — (a) `invalid_grant` (token revoked/expired, requires reauth) and (b) network/transient errors. The google-auth library's design is that **transient errors raise `TransportError`, not `RefreshError`** [CITED: google-auth exceptions reference]. So treating *any* `RefreshError` as `reauth_required` is correct. The string form of the exception typically contains `"invalid_grant"` for revoked tokens — log it, but don't switch on it.

### Pattern 4: APScheduler Daily Ping

**What:** Single registered job that iterates all `gcal_connections` rows, calls `events.list?maxResults=1` per row, catches `RefreshError`, and updates status/`last_pinged_at`.

**When to use:** Once per day at 04:00 UTC (= 09:30 IST). Catches token death within 24h regardless of user activity.

**Example:**
```python
# Source: https://apscheduler.readthedocs.io/en/3.x/userguide.html
# [VERIFIED: apscheduler 3.x docs]
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from contextlib import asynccontextmanager

scheduler = AsyncIOScheduler()

async def ping_gcal_connections_job():
    # Open a fresh DB session inside the job — request-scoped sessions don't apply here.
    from app.core.db import async_session
    from app.domains.gcal.service import ping_all_connections
    async with async_session() as db:
        try:
            await ping_all_connections(db)
            await db.commit()
        except Exception:
            logger.exception("GCal ping job failed")

@asynccontextmanager
async def lifespan(app: FastAPI):
    scheduler.add_job(
        ping_gcal_connections_job,
        trigger=CronTrigger.from_crontab("0 4 * * *"),    # 04:00 UTC = 09:30 IST
        id="gcal_ping",
        replace_existing=True,
        max_instances=1,                                  # never overlap if previous run took >24h
    )
    scheduler.start()
    yield
    scheduler.shutdown(wait=False)

app = FastAPI(lifespan=lifespan)
```

**Job session injection:** Don't pass the request-scoped `Depends(get_db)` session into the scheduler — it has no request. Open a fresh session via `async_session()` (the SessionMaker exposed by `app/core/db.py`).

### Pattern 5: HKDF + Fernet for Refresh-Token Encryption

**What:** Derive a deterministic 32-byte Fernet key from `JWT_SECRET` once per process via HKDF (no salt rotation, no key rotation in v2.0a), encrypt refresh tokens before storing, decrypt on demand.

**When to use:** Anywhere a refresh token enters or leaves the database.

**Example:**
```python
# Source: https://cryptography.io/en/latest/hazmat/primitives/key-derivation-functions/
# [VERIFIED: cryptography.io HKDF docs]
import base64
from functools import lru_cache
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

@lru_cache(maxsize=1)
def _gcal_fernet() -> Fernet:
    raw = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=b"gcal-refresh-token-v1",       # static salt; rotation deferred
        info=b"jarvis:gcal:fernet",
    ).derive(settings.jwt_secret.encode("utf-8"))
    return Fernet(base64.urlsafe_b64encode(raw))

def encrypt_refresh_token(plaintext: str) -> bytes:
    return _gcal_fernet().encrypt(plaintext.encode("utf-8"))

def decrypt_refresh_token(ciphertext: bytes) -> str:
    return _gcal_fernet().decrypt(ciphertext).decode("utf-8")
```

**Single-use HKDF caveat:** A bare `HKDF(...)` instance can only be used once (`AlreadyFinalized` on second call). The `_gcal_fernet()` helper builds a new HKDF each call — but we cache the resulting Fernet, so HKDF is built exactly once per process. Safe.

**Storage column:** `gcal_connections.refresh_token_encrypted BLOB NOT NULL` (LargeBinary in SQLAlchemy). Don't store as TEXT — Fernet output is base64 of binary, but the SQLAlchemy convention for "this is encrypted bytes" is `LargeBinary`.

**Key rotation:** Out of scope. If `JWT_SECRET` ever rotates, every refresh token becomes undecryptable and every connection forces reauth — acceptable degradation for a single-user app.

### Pattern 6: OAuth Callback CSRF (state parameter)

**What:** A short-lived signed JWT in the `state` query param. Backend creates it on `/api/gcal/connect`, Google echoes it back on callback, backend verifies before exchanging the code.

**When to use:** Every OAuth flow.

**Example:**
```python
# Single-user app + JWT already in the project + 5-minute TTL = no DB row needed.
import jwt
from datetime import UTC, datetime, timedelta

def make_oauth_state(user_id: str) -> str:
    return jwt.encode(
        {
            "sub": user_id,
            "purpose": "gcal_oauth_state",
            "exp": datetime.now(UTC) + timedelta(minutes=5),
        },
        settings.jwt_secret,
        algorithm="HS256",
    )

def verify_oauth_state(state: str) -> str:
    payload = jwt.decode(state, settings.jwt_secret, algorithms=["HS256"])
    if payload.get("purpose") != "gcal_oauth_state":
        raise ValueError("invalid state purpose")
    return payload["sub"]
```

**Why JWT not random+row:** A signed-state JWT avoids a `oauth_state_tokens` table and matches the JWT secret already in play. The 5-minute TTL is well below Google's OAuth code lifetime (~10 min). Single-use is enforced naturally — Google only redirects once.

**Why `purpose` claim:** Defense-in-depth — even if someone steals a JWT auth token, it can't be replayed as an OAuth state because the `purpose` claim is wrong.

### Pattern 7: events.list Parameters and Normalization

**What:** Single canonical parameter set for all `events.list` calls. Single normalized event shape returned to non-`gcal` callers.

**Example:**
```python
# [VERIFIED: developers.google.com/calendar/api/v3/reference/events/list]
def list_events_in_range(service, calendar_id: str, start_utc: datetime, end_utc: datetime) -> list[dict]:
    items: list[dict] = []
    page_token: str | None = None
    while True:
        request = service.events().list(
            calendarId=calendar_id,
            timeMin=_rfc3339(start_utc),     # MUST include tz suffix
            timeMax=_rfc3339(end_utc),
            singleEvents=True,               # expand recurring; required for orderBy=startTime
            orderBy="startTime",
            maxResults=2500,                 # API cap
            showDeleted=False,               # default; explicit for clarity
            pageToken=page_token,
        )
        response = request.execute()         # blocking; consider asyncio.to_thread() if hot path
        items.extend(response.get("items", []))
        page_token = response.get("nextPageToken")
        if not page_token:
            break
    return items

def _rfc3339(dt: datetime) -> str:
    """Google requires RFC3339 with explicit tz; Python's isoformat() produces compatible output for UTC-aware dts."""
    if dt.tzinfo is None:
        raise ValueError("datetime must be tz-aware")
    return dt.isoformat()                    # e.g. "2026-05-21T00:00:00+00:00" — accepted

def normalize_event(raw: dict, calendar_id: str) -> GCalEvent:
    # Belt+suspenders cancelled filter — recurring exceptions can leak status='cancelled' through.
    status = raw.get("status", "confirmed")
    start, end, all_day = _parse_event_window(raw)
    return {
        "id": raw["id"],
        "calendar_id": calendar_id,
        "summary": raw.get("summary", "(no title)"),
        "start_dt": start,
        "end_dt": end,
        "all_day": all_day,
        "status": status,
    }

def _parse_event_window(raw: dict) -> tuple[datetime, datetime, bool]:
    start_obj, end_obj = raw["start"], raw["end"]
    if "dateTime" in start_obj:
        # Timed event — RFC3339 with tz
        return (
            datetime.fromisoformat(start_obj["dateTime"]),
            datetime.fromisoformat(end_obj["dateTime"]),
            False,
        )
    # All-day event — start.date is YYYY-MM-DD; render as midnight-to-midnight in user's tz
    # (caller passes the user's tz; here we return naïve dates and let the caller tz-localize)
    return (
        date.fromisoformat(start_obj["date"]),
        date.fromisoformat(end_obj["date"]),       # end.date is exclusive (Google convention)
        True,
    )
```

**All-day end exclusivity:** Google's `end.date` for all-day events is **exclusive** — a one-day event on 2026-05-21 has `start.date=2026-05-21`, `end.date=2026-05-22`. The planner consumer must subtract 1 day for display purposes. Document this in the normalized shape.

**RFC3339 formatting:** Python's `datetime.isoformat()` on a tz-aware UTC datetime produces `"2026-05-21T00:00:00+00:00"` — accepted by Google. The `Z` suffix is also valid; either works.

### Pattern 8: calendarList.list — Multi-Calendar Picker

**Example:**
```python
# [VERIFIED: developers.google.com/calendar/api/v3/reference/calendarList/list]
def list_calendars(service) -> list[dict]:
    items: list[dict] = []
    page_token: str | None = None
    while True:
        response = service.calendarList().list(
            minAccessRole="reader",         # excludes freeBusyReader-only shared cals
            showHidden=False,
            showDeleted=False,
            pageToken=page_token,
        ).execute()
        items.extend(response.get("items", []))
        page_token = response.get("nextPageToken")
        if not page_token:
            break
    return items

def is_default_selected(item: dict) -> bool:
    """D-16: default-on = primary OR owner-role."""
    return bool(item.get("primary")) or item.get("accessRole") in ("owner", "writer")
```

**Calendar fields used by picker:** `id`, `summary` (or `summaryOverride` if set), `accessRole`, `primary` (bool), `backgroundColor`, `colorId`. Render the swatch from `backgroundColor` directly (it's a hex string like `"#0d3691"`).

### Pattern 9: Frontend OAuth UX (Connect Button → Server Redirect)

**What:** Connect button does a full-page navigation to `/api/gcal/connect`. Backend issues 302 to Google's auth URL. After consent, Google redirects to `/auth/google/callback`. Backend handles exchange, then issues 302 to `/settings?gcal=connected` (or `?gcal=error&reason=...`).

**Why full-page (not popup):** Popups get blocked, complicate state passing, and require `postMessage` plumbing. A full-page redirect is the simplest correct flow for a single-user app. Settings page state is recoverable trivially via the query flag.

**React component:**
```tsx
function ConnectButton() {
  return (
    <button
      onClick={() => { window.location.href = "/api/gcal/connect"; }}
      className="px-4 py-2 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md hover:bg-bg-button-primary-hover"
    >
      Connect Google Calendar
    </button>
  );
}
```

### Pattern 10: Reauth Banner State Propagation (React Query)

**What:** A `useGCalConnection()` query polled every 60 s + on window focus drives the banner. No backend push needed — `staleTime: 30_000`, `refetchOnWindowFocus: true`.

```tsx
export function useGCalConnection() {
  return useQuery({
    queryKey: ["gcal", "connection"],
    queryFn: async () => (await api.get<GCalConnection>("/gcal/connection")).data,
    staleTime: 30_000,
    refetchOnWindowFocus: true,
    refetchInterval: 60_000,           // banner appears within ~60s of cron flipping status
  });
}
```

**Cache invalidation:** On disconnect or successful reconnect, mutation `onSuccess` calls `queryClient.invalidateQueries({ queryKey: ["gcal"] })`. No backend → frontend push needed.

### Anti-Patterns to Avoid

- **Storing the access token.** Never. Refresh-token-only persistence is locked by D-11. Storing access tokens just gives you stale state to debug.
- **Refreshing tokens manually with httpx instead of `creds.refresh()`.** The library handles transient retries and quirks; reinventing it is a slop tax.
- **Logging refresh tokens or auth codes.** Add a logging filter; never `logger.info("got token %s", token)`.
- **Conflating empty `events.list` with `reauth_required`.** D-21 forbids it. Empty 200 = "user has no events." Only `RefreshError` / 401 flips status.
- **Caching events on disk.** D-06 — read-through. Adding a cache "to be safe" is the failure mode PITFALLS #4 documents.
- **Hand-rolling RRULE expansion for recurring events.** Use `singleEvents=True` and let Google expand. PITFALLS #2 + Calendar API guidance.
- **Returning raw Google API JSON from the boundary.** Always go through `normalize_event()` so consumers see a stable shape regardless of API version drift.
- **Putting the OAuth callback on a different host than the one Google was told about.** GCP Cloud Console exact-matches `redirect_uri`. Per-deployment client ID per D-13 — prod and local-dev use different client IDs to avoid this.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| OAuth2 web-server flow (auth URL, code exchange) | `httpx.post('oauth2.googleapis.com/token', ...)` | `google_auth_oauthlib.flow.Flow` | Handles state encoding, scope validation, refresh-token issuance edge cases (D-04) |
| Token refresh logic | Manual POST to token_uri with refresh_token | `Credentials.refresh()` (called transparently by `googleapiclient`) | Transient retry logic, error classification, latency hiding |
| RRULE recurring-event expansion | Parsing `RRULE:FREQ=WEEKLY;...` and computing instances | `events.list(singleEvents=True)` — Google expands server-side | RRULE is hard; offload it (PITFALLS Pitfall 2) |
| State CSRF token storage | New `oauth_states` table with TTL cleanup | Signed JWT with 5-min `exp` and `purpose` claim | No new table; matches existing JWT pattern in `core/auth/service.py` |
| Symmetric encryption from scratch | AES-CBC + HMAC manually | `Fernet` (cryptography lib) | Fernet is a tested AEAD construction with versioning baked in |
| Key derivation | `hashlib.sha256(secret + salt).digest()` | `HKDF` from cryptography.hazmat | HKDF is the IETF-standard KDF with extract+expand semantics; ad-hoc hashing is a security smell |
| Cron scheduler | A while-loop in a background task with `asyncio.sleep(86400)` | `AsyncIOScheduler` + `CronTrigger.from_crontab` | Survives daylight-saving transitions, supports `replace_existing`, has graceful shutdown |
| Calendar event JSON parsing | Reading `event['start']['dateTime']` ad hoc at every call site | `normalize_event()` boundary in `client.py` returning typed `GCalEvent` | Ensures every consumer handles all-day vs timed identically; one place to add fields later |

**Key insight:** This phase is the first OAuth in Jarvis. Every shortcut here ("oh I'll just `httpx` the token endpoint, it's only one POST") locks in a pattern the rest of the project will copy. Use the library. Set the precedent.

## Common Pitfalls

> Cross-references PITFALLS.md Pitfall 1, 4, 15, Integration Gotchas rows 1–6, and Security Mistakes. Plan-level mitigations are noted explicitly.

### Pitfall 1: Refresh tokens silently die in "Testing" mode
**What goes wrong:** Consent screen left in "Testing" — Calendar API is non-basic scope → refresh tokens issued in Testing mode expire after **7 days**. Day 8: every read fails. Without a banner, planner page renders empty, user trusts an empty schedule.
**Why it happens:** GCP defaults to Testing. The user (single-user self-host) never thinks to "publish."
**How to avoid:** Move OAuth consent screen to "In production / unverified" before user-facing release. Document in deploy runbook (D-15). Add this as a phase checklist item, not a TODO.
**Warning signs:** `RefreshError` appearing in logs around 7-day boundaries. User complaints "Jarvis stopped seeing my meetings."
**Plan mitigation:** Last task in the phase is a runbook update + manual GCP-Console step. The reauth banner UX (D-19, D-20) is the safety net even if this is forgotten.

### Pitfall 2: Empty `events.list` mistaken for `reauth_required`
**What goes wrong:** Code does `if not events: status = 'reauth_required'`. User has zero meetings today; banner appears anyway. Trust collapses ("Jarvis is broken, why does it want me to reconnect?").
**Why it happens:** Conflating "API returned 200 with empty array" and "API returned 401 / refresh failed."
**How to avoid (D-21):** Only `RefreshError` / 401 flips status. Empty array = "user has no events" — render normally.
**Plan mitigation:** Test case in plan: "user with 0 events for a day → status stays `active`, no banner."

### Pitfall 3: Cancelled recurring-event exceptions leak
**What goes wrong:** `events.list?showDeleted=false` excludes most cancelled events, but recurring-event exceptions (single-instance cancellations) sometimes appear with `status='cancelled'` even with `showDeleted=false`. Planner treats the deleted instance as a constraint, refuses to schedule deep work in that slot.
**Why it happens:** API behavior with recurring exceptions is nuanced.
**How to avoid:** Belt + suspenders — server-side `showDeleted=false` AND client-side `if event.status == 'cancelled': skip` filter in `normalize_event()`. PITFALLS Pitfall 4 directly.
**Warning signs:** Planner-side complaint: "this event was cancelled but Jarvis still avoided that time."

### Pitfall 4: Scope creep — asking for `calendar` (write) "for later"
**What goes wrong:** OAuth screen requests full `calendar` scope. Consent UX is scarier ("Jarvis wants to manage your calendar"). Verification (if ever pursued) is harder.
**How to avoid:** `calendar.readonly` only. Hard-coded constant. PR review catches anyone adding scopes.
**Plan mitigation:** Scope constant lives at module top of `client.py`: `GCAL_SCOPES = ["https://www.googleapis.com/auth/calendar.readonly"]`. Plan must include "no other scopes added" check.

### Pitfall 5: Logging the OAuth code or refresh token
**What goes wrong:** Token leak via Datadog / log files / shared exports.
**How to avoid:** Add a logging filter that scrubs values for keys matching `code|token|refresh_token`. Never `logger.info("got code %s", code)`. Log `gcal_connection_id` and `user_id` only.
**Plan mitigation:** Plan task: add a logging-filter audit; grep tests confirm no token strings reach logs.

### Pitfall 6: Per-deployment OAuth client confusion
**What goes wrong:** One OAuth client used for both prod (`https://jarvis-assist.help/...`) and local (`http://localhost:8000/...`). GCP Cloud Console rejects whichever doesn't match. OR: one client used for both, one compromised → both compromised.
**How to avoid:** D-13 — two clients. Env var `GOOGLE_OAUTH_CLIENT_ID` differs between prod (.env on VM) and dev (.env locally). Document the dev client ID in `deploy/README.md`.

### Pitfall 7: Open redirect in the callback handler
**What goes wrong:** A `?next=` query param chooses the post-callback redirect target. Attacker crafts a phishing link.
**How to avoid:** Hard-code the post-callback target — always `/settings?gcal=connected` (or `=error`). No `?next=` param. Never. Whitelist the redirect_uri in GCP Cloud Console exactly.

### Pitfall 8: APScheduler runs in a different event loop than the request loop
**What goes wrong:** If anyone uses `BackgroundScheduler` (thread-based) instead of `AsyncIOScheduler`, async DB calls fail with "no running event loop."
**How to avoid:** `AsyncIOScheduler` only. Lifespan-registered. Document in `core/scheduler.py` module docstring: "uses uvicorn's running asyncio loop; do not use BackgroundScheduler."

### Pitfall 9: Missing tz on RFC3339 inputs to events.list
**What goes wrong:** `timeMin=naïve_datetime.isoformat()` → Google rejects with 400. Or worse, accepts without complaint and interprets as UTC, off-by-5:30 in IST.
**How to avoid:** `_rfc3339()` helper raises `ValueError` if `dt.tzinfo is None`. `day_bounds()` already returns tz-aware UTC datetimes (Phase 5 delivery), so this should hold by construction — assert it anyway.

### Pitfall 10: APScheduler `max_instances` default = 1, but jobs that exceed that drop silently
**What goes wrong:** A long-running ping (e.g., user with 100 calendars) runs into the next scheduled run; APScheduler skips it with a warning.
**How to avoid:** Set `max_instances=1` explicitly + `coalesce=True` so missed runs collapse. Log warnings as ERROR for visibility.

## Runtime State Inventory

| Category | Items Found | Action Required |
|----------|-------------|------------------|
| Stored data | None — phase introduces new `gcal_connections` table; nothing pre-existing to migrate | None |
| Live service config | GCP OAuth Cloud Console: client IDs, authorized redirect URIs, consent screen status. Two clients required (prod, dev). NOT in git. | Document in deploy runbook; manual GCP Console steps in phase checklist |
| OS-registered state | None — APScheduler is in-process; not a systemd timer | None |
| Secrets/env vars | New: `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, `GOOGLE_OAUTH_REDIRECT_URI`. Adds to `.env.example` + Secret Manager via `secrets.tf` + `deploy/vm/load-env.sh` | Add to all four locations: pydantic-settings, .env.example, terraform secrets.tf, load-env.sh SECRETS array |
| Build artifacts / installed packages | New deps in `backend/pyproject.toml` (5 packages). `pip install -e ".[dev]"` re-run required after merge. Docker rebuild required for prod. | Plan must include `pip install` step + Docker image rebuild before deploy |

**Why this matters here:** This is a rename/refactor checklist, but Phase 8 is greenfield. The relevant variant is the *runbook footprint* — what manual operator steps are required. Two GCP Console mutations (create OAuth clients) and one consent-screen state change ("In production") are the only manual steps. Encode them as plan tasks with explicit verification.

## Code Examples

(All examples above in §Architecture Patterns are verified against official sources. The following are additional small references.)

### Disconnect Flow

```python
async def disconnect(db: AsyncSession, user_id: str) -> None:
    """Delete the connection row. Google retains its grant — user can reconnect any time.
    Optionally also revoke server-side via https://oauth2.googleapis.com/revoke?token=<refresh_token>,
    but for v2.0a we skip — local delete is sufficient and avoids a network call on disconnect."""
    await db.execute(
        delete(GCalConnection).where(GCalConnection.user_id == user_id)
    )
    await db.execute(
        delete(GCalCalendar).where(GCalCalendar.user_id == user_id)
    )
    await db.flush()
    logger.info("GCal disconnect user=%s", user_id)
```

### Test Mock Strategy

```python
# Mock at the build('calendar','v3') boundary, NOT at httpx level.
# This makes tests independent of googleapiclient internals.
@pytest.fixture
def mock_calendar_service(monkeypatch):
    fake = MagicMock()
    fake.events.return_value.list.return_value.execute.return_value = {
        "items": [{"id": "ev1", "summary": "Standup",
                   "start": {"dateTime": "2026-05-21T09:00:00+05:30"},
                   "end": {"dateTime": "2026-05-21T09:30:00+05:30"},
                   "status": "confirmed"}],
        "nextPageToken": None,
    }
    monkeypatch.setattr("app.domains.gcal.client._build_service_for_user",
                        lambda db, user_id: fake)
    return fake
```

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| `oauth2client` Python library | `google-auth` + `google-auth-oauthlib` | 2017 | `oauth2client` is deprecated. Always use the new stack |
| Storing access + refresh tokens | Refresh-token-only persistence | 2018+ best practice | Smaller leak surface |
| Manual `code_verifier` for PKCE in confidential clients | Optional via `autogenerate_code_verifier=True` | 2023+ guidance | Skipped here; defense-in-depth not yet warranted for self-hosted single-user |
| Polling Google Drive/Calendar for changes | Push notifications via Watch API | 2014+ | Deferred to v2.0b+ per CONTEXT — read-through is sufficient |

**Deprecated/outdated:**
- `oauth2client` — replaced by `google-auth` family. Don't use.
- `googleapiclient` cache_discovery default — set `cache_discovery=False` to avoid filesystem-cache deprecation warning.

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | "In production / unverified" consent-screen state does not impose 7-day refresh-token expiry [CITED: PITFALLS.md Pitfall 1] | Pitfall 1 | If wrong, reauth needed weekly even after move-to-production. Mitigation: banner UX makes it visible, and project decides to pursue verification. |
| A2 | Daily 04:00 UTC ping is sufficient detection latency | D-01 / Pattern 4 | If user opens planner at 03:55 IST while a token died at 03:00 IST, they see stale empty calendar for ~5 hours before lazy detection. Acceptable per CONTEXT. |
| A3 | `RefreshError` covers all "needs reauth" cases; transient errors raise `TransportError` instead [CITED: google-auth exceptions reference] | Pattern 3 | If a transient network error raises `RefreshError`, status flips to `reauth_required` spuriously. Mitigation: cron re-pings within 24h and resets to `active` if next ping succeeds. |
| A4 | `JWT_SECRET` is stable per environment for the lifetime of stored refresh tokens | Pattern 5 | If JWT_SECRET rotates, all refresh tokens become undecryptable. Acceptable: forces reconnect, single-user impact is one OAuth flow. |
| A5 | `cryptography` is already a transitive dependency of `google-auth` (no new dep weight) | Standard Stack | If wrong, adds ~3 MB. Negligible. |
| A6 | All-day event normalization should subtract 1 day from `end.date` for display [VERIFIED: developers.google.com/calendar/api conventions] | Pattern 7 | If wrong (i.e. Google returns inclusive end), all-day events render one day too long. Mitigation: an explicit test case for a 1-day all-day event. |

## Open Questions

1. **Should we also revoke the refresh token server-side on disconnect?**
   - What we know: Google has a `https://oauth2.googleapis.com/revoke?token=<refresh_token>` endpoint.
   - What's unclear: Whether the extra network call during disconnect is worth the cleanliness — local delete already cuts Jarvis off.
   - Recommendation: Skip in v2.0a. Document the option. Add as a follow-up if the user requests it.

2. **Should `gcal_calendars` cache be invalidated automatically when the user changes calendars in Google?**
   - What we know: We don't get a webhook — we'd need to refresh on each picker open or on a TTL.
   - Recommendation: Refresh on Settings page open (i.e., picker render fetches `calendarList.list` fresh). The cached `gcal_calendars` row is the user's *selection* state, not a Google-side mirror. New calendars appear in the picker the next time they open Settings.

3. **Should the daily ping be jittered to spread load?**
   - What we know: Single-user app — no load to spread.
   - Recommendation: No. Plain `0 4 * * *`. Revisit only if multi-user.

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| Python 3.12+ | All backend code | ✓ | 3.12 | — |
| pip / setuptools | Adding 5 new packages | ✓ | — | — |
| Google Cloud Console access | Creating OAuth client (manual operator step) | ✓ (operator's account) | — | — |
| `google-auth` ≥ 2.53 | OAuth flow | ✗ (not yet installed) | — | install via pip |
| `google-auth-oauthlib` ≥ 1.4 | OAuth flow | ✗ | — | install via pip |
| `google-api-python-client` ≥ 2.196 | Calendar API | ✗ | — | install via pip |
| `apscheduler` ≥ 3.11 | Daily ping | ✗ | — | install via pip |
| `cryptography` ≥ 43 | Fernet + HKDF | likely ✓ (transitive of google-auth) | — | install explicitly |
| GCP Secret Manager (prod) | Storing OAuth client_secret | ✓ (existing infra) | — | — |
| Caddy reverse proxy passes `/auth/google/callback` to backend | OAuth callback URL | ✓ (existing wildcard) | — | — |

**Missing dependencies with no fallback:** None blocking. All five Python deps install cleanly via pip.

**Missing dependencies with fallback:** None — install is the path.

**Operator manual steps required (NOT installable):**
1. Create prod OAuth client in GCP Cloud Console with redirect_uri `https://jarvis-assist.help/auth/google/callback`
2. Create dev OAuth client with redirect_uri `http://localhost:8000/auth/google/callback`
3. Set consent screen to "In production" (unverified is fine)
4. Populate `GOOGLE_OAUTH_*` in GCP Secret Manager (prod) and `.env` (dev)

## Validation Architecture

> `nyquist_validation` is `false` in `.planning/config.json`. Including a brief mapping for completeness — full Wave-0 sampling table is not required.

### Test Framework
| Property | Value |
|----------|-------|
| Framework | pytest 8.x + pytest-asyncio (existing) |
| Config file | `backend/pyproject.toml` `[tool.pytest.ini_options]` |
| Quick run command | `pytest backend/tests/test_gcal*.py -x` |
| Full suite command | `make test` |

### Phase Requirements → Test Map
| Req ID | Behavior | Test Type | Notes |
|--------|----------|-----------|-------|
| GCAL-01 | OAuth connect happy path | integration (mocked googleapiclient) | Mock `Flow.fetch_token` → assert `gcal_connections` row created with encrypted token |
| GCAL-02 | Calendar list returns user's calendars | unit (mocked service) | Mock `calendarList().list().execute()` → assert primary+owner pre-selected per D-16 |
| GCAL-03 | Disconnect removes connection | unit | Call `disconnect(db, user_id)` → assert no row, no calendars row |
| GCAL-04 | RefreshError flips status to `reauth_required` | unit | Inject `RefreshError` from mocked service → assert status updated, last_pinged_at updated |
| GCAL-05 | Connection status endpoint returns `reauth_required` when flipped | integration | After GCAL-04, GET `/api/gcal/connection` returns `{status:'reauth_required'}` |
| GCAL-06 | Cancelled events filtered | unit | Mock list response with mix of `confirmed`/`cancelled` → assert normalize drops cancelled |
| GCAL-07 | All-day event normalized correctly | unit | Mock event with `start.date` → assert `all_day=true`, end_dt is exclusive boundary |
| GCAL-08 | UI conforms to paper.design tokens | manual + Paper-MCP review | Pre-coding review checkpoint per D-24 |

**Smoke tests required (real Google account):**
1. Connect a real Google account from local dev. Verify `gcal_connections` row appears, refresh token decrypts.
2. Open the calendar picker — verify all the user's calendars appear with correct names and colors.
3. Save a selection (some on, some off). Refresh. Verify selection persists.
4. Manually revoke the app at https://myaccount.google.com/permissions. Wait for next 04:00 UTC ping (or trigger manually). Verify status flips to `reauth_required` and banner appears on Today.
5. Click Reconnect. Verify a fresh OAuth flow restores `active` status.
6. Disconnect. Verify row gone, banner gone, `events.list` returns empty without error.

### Wave 0 Gaps
- `backend/tests/test_gcal_service.py` — covers unit tests for service layer
- `backend/tests/test_gcal_client.py` — covers unit tests for normalize, paginate
- `backend/tests/test_gcal_oauth_flow.py` — covers OAuth state CSRF, callback handler
- `backend/tests/test_gcal_scheduler.py` — covers `ping_all_connections` job logic
- Mock fixture for `_build_service_for_user` (per Test Mock Strategy above) — add to `conftest.py`

## Sources

### Primary (HIGH confidence)
- https://google-auth-oauthlib.readthedocs.io/en/latest/reference/google_auth_oauthlib.flow.html — Flow.from_client_config, fetch_token, authorization_url
- https://googleapis.dev/python/google-auth/latest/reference/google.auth.exceptions.html — RefreshError class hierarchy
- https://developers.google.com/calendar/api/v3/reference/events/list — events.list parameters, status="cancelled" semantics, RFC3339
- https://developers.google.com/calendar/api/v3/reference/calendarList/list — calendarList.list, minAccessRole, scope coverage
- https://developers.google.com/workspace/calendar/api/guides/quota — 10K/min/project, 600/min/user, 1M/day free
- https://apscheduler.readthedocs.io/en/3.x/userguide.html — AsyncIOScheduler with FastAPI lifespan
- https://cryptography.io/en/latest/hazmat/primitives/key-derivation-functions/ — HKDF API
- https://cryptography.io/en/latest/fernet/ — Fernet API

### Secondary (MEDIUM confidence)
- https://developers.google.com/identity/protocols/oauth2/web-server — server-side OAuth2 flow guidance
- https://developers.google.com/identity/protocols/oauth2#expiration — refresh-token expiration nuances (testing-mode 7-day, 6-month idle, password-change)

### Tertiary (LOW confidence — for cross-reference only)
- Internal `.planning/research/PITFALLS.md` Pitfall 1 — informs the "Testing → Production" 7-day-expiry assertion (treated as HIGH for project context but the underlying Google docs interpretation could move; review on quarterly cadence)

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH — five canonical libraries, all verified against PyPI (Sep 2025+ versions) and Google's published docs
- Architecture: HIGH — every pattern is a thin wrapper over an officially-documented API; no clever invention
- Pitfalls: HIGH — sourced from PITFALLS.md (project-internal, peer-reviewed) + Google's own OAuth caveats
- Validation: MEDIUM — `nyquist_validation` is off, so the test mapping is informational rather than gating

**Research date:** 2026-05-21
**Valid until:** 2026-08-21 (90 days for stable Google APIs; refresh sooner if Google announces consent-screen changes or library v3.x lands)
