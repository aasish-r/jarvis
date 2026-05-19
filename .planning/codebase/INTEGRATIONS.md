# External Integrations

**Analysis Date:** 2026-05-19

## APIs & External Services

**AI/LLM:**
- DeepSeek (default model `deepseek/deepseek-chat`) - AI extraction, narration, insights, food lookup
  - SDK/Client: `litellm` via `backend/app/ai/llm.py` (`LiteLLMClient` class)
  - Auth: `LLM_API_KEY` env var
  - Supports any LiteLLM-compatible provider (OpenAI, Anthropic, etc.) by changing `LLM_MODEL`
  - Multiple model slots: `LLM_EXTRACTION_MODEL`, `LLM_PLANNING_MODEL`, `LLM_SIMPLE_MODEL` (all fall back to `LLM_MODEL`)

**Nutrition Data:**
- USDA FoodData Central API - Nutritional data lookup for food items
  - Client: `httpx.AsyncClient` in `backend/app/ai/food_lookup.py`
  - Endpoint: `https://api.nal.usda.gov/fdc/v1/foods/search`
  - Auth: `USDA_API_KEY` env var (optional; LLM fallback if missing)
  - Timeout: 4 seconds

**Messaging:**
- Telegram Bot API - Primary input channel, notifications, inline actions
  - Client: Custom `TelegramClient` class in `backend/app/domains/telegram/client.py`
  - Base URL: `https://api.telegram.org/bot{token}`
  - Auth: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET`, `TELEGRAM_BOT_USERNAME`
  - Features: webhook receive, send messages, inline keyboards, callback queries, file download, photo ingest

## Data Storage

**Databases:**
- SQLite (async via aiosqlite)
  - Connection: `DATABASE_URL` env var (default: `sqlite+aiosqlite:///{project_root}/data/jarvis.db`)
  - Client: SQLAlchemy 2.0 async engine + sessionmaker (`backend/app/core/db.py`)
  - Migrations: Alembic (`backend/alembic/`)
  - Production path: `/data/jarvis.db` on persistent disk

**File Storage:**
- Google Cloud Storage (GCS) - Comment image attachments
  - Bucket: `GCS_COMMENTS_BUCKET` env var (Terraform-provisioned: `{project_id}-comments`)
  - Client: `google-cloud-storage` SDK (`backend/app/domains/comments/storage.py`)
  - Pattern: Signed URLs (v4) for direct browser upload/download; backend never holds image bytes
  - Signing: IAM signBlob on GCE (no local private key); local dev uses JSON key file
  - Second bucket for DB backups: `{project_id}-backups` (14-day lifecycle)

**Caching:**
- None (no Redis/Memcached; all state in SQLite)

## Authentication & Identity

**Auth Provider:**
- Custom JWT-based authentication
  - Implementation: `backend/app/core/auth/service.py`
  - Password hashing: bcrypt
  - Token: PyJWT with HS256 algorithm
  - Secret: `JWT_SECRET` env var (auto-generated 64-char in production via Terraform)  <!-- pragma: allowlist secret -->
  - Expiry: 30 days (configurable via `JWT_EXPIRY_DAYS`)
  - Transport: Bearer token in `Authorization` header
  - Frontend storage: `localStorage` key `jarvis_token` (`frontend/src/api/client.ts`)

## Monitoring & Observability

**Error Tracking:**
- None (no Sentry/Datadog/etc.)
- Unhandled exceptions logged with request ID (`backend/app/main.py`)

**Logs:**
- Structured stderr logging with request ID correlation (`backend/app/core/logging.py`)
- Format: `%(asctime)s %(levelname)-5s %(request_id)s %(name)-30s | %(message)s`
- Production: Docker gcplogs driver → GCP Cloud Logging (`deploy/vm/docker-compose.prod.yml`)
- Access via: `make logs` (journalctl) or `make logs-cloud` (gcloud logging read)

## CI/CD & Deployment

**Hosting:**
- Google Cloud Platform (GCP)
  - Compute: e2-micro VM (Ubuntu 22.04 LTS) - `deploy/terraform/compute.tf`
  - Container Registry: Artifact Registry (Docker format) - `deploy/terraform/artifact_registry.tf`
  - Secrets: Secret Manager - `deploy/terraform/secrets.tf`
  - Storage: GCS (backups + attachments) - `deploy/terraform/storage.tf`
  - Networking: Static IP, default VPC - `deploy/terraform/network.tf`
  - IAM: Workload Identity Federation for GitHub Actions - `deploy/terraform/wif.tf`

**CI Pipeline:**
- GitHub Actions
  - CI: `.github/workflows/ci.yml` - lint + test on PRs and main pushes
  - Deploy: `.github/workflows/deploy.yml` - build Docker, push to Artifact Registry, SSH restart, smoke test
  - Trigger: Deploy runs after successful CI on main branch
  - Auth: Workload Identity Federation (OIDC, no long-lived keys)

**Reverse Proxy:**
- Caddy - automatic HTTPS via Let's Encrypt (`deploy/vm/Caddyfile.tmpl`)
- Domains: `jarvis-assist.help` (primary), `{subdomain}.duckdns.org` (fallback)
- www redirect to apex

**DNS:**
- DuckDNS - Dynamic DNS fallback
  - Auth: `DUCKDNS_TOKEN`, `DUCKDNS_SUBDOMAIN` env vars
  - Update: systemd timer (`deploy/vm/duckdns-update.timer`)

## Environment Configuration

**Required env vars:**
- `LLM_API_KEY` - API key for LLM provider (critical for AI features)
- `JWT_SECRET` - HMAC secret for JWT signing (critical for auth)

**Optional env vars:**
- `LLM_MODEL` - Default: `deepseek/deepseek-chat`
- `LLM_EXTRACTION_MODEL` - Override for extraction tasks
- `LLM_PLANNING_MODEL` - Override for planning tasks
- `LLM_SIMPLE_MODEL` - Override for simple classification tasks
- `DATABASE_URL` - Default: `sqlite+aiosqlite:///{project_root}/data/jarvis.db`
- `TELEGRAM_BOT_TOKEN` - Telegram bot integration
- `TELEGRAM_BOT_USERNAME` - Telegram bot username
- `TELEGRAM_WEBHOOK_SECRET` - Webhook verification
- `USDA_API_KEY` - USDA FoodData Central (nutrition lookup)
- `GCS_COMMENTS_BUCKET` - GCS bucket for comment attachments
- `LOG_LEVEL` - Default: `INFO`

**Secrets location:**
- Development: `.env` file in project root (gitignored)
- Production: GCP Secret Manager (pulled by `load-env.sh` on VM boot → `/etc/jarvis/.env`)
- Terraform manages secret creation/rotation (`deploy/terraform/secrets.tf`)

## Webhooks & Callbacks

**Incoming:**
- `POST /webhook/telegram` - Telegram Bot API webhook endpoint (`backend/app/domains/telegram/router.py`)
  - Verified via `X-Telegram-Bot-Api-Secret-Token` header
  - Handles: messages (text, photos, captions), callback queries (inline buttons)
  - Setup: `make telegram-setup` registers webhook URL with Telegram

**Outgoing:**
- None (no outbound webhooks to external services)

## GCP Services Used

| Service | Purpose | Terraform Resource |
|---------|---------|-------------------|
| Compute Engine | Application VM (e2-micro) | `google_compute_instance.jarvis` |
| Artifact Registry | Docker image storage | `google_artifact_registry_repository.jarvis` |
| Cloud Storage | DB backups + comment attachments | `google_storage_bucket.backups`, `...comments_attachments` |
| Secret Manager | Env var secrets | `google_secret_manager_secret.jarvis` |
| IAM | WIF for GitHub, VM service account | `google_iam_workload_identity_pool.github` |
| Cloud Logging | Container logs via gcplogs driver | (implicit via Docker logging driver) |
| Monitoring | Email notification channel for alerts | `google_monitoring_notification_channel.email` |

---

*Integration audit: 2026-05-19*
