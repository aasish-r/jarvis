# Jarvis Deployment Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship Jarvis to a GCE e2-micro VM at `https://<sub>.duckdns.org` via Terraform + a single `make deploy` command, with daily SQLite backups to GCS and CI/CD via GitHub Actions using Workload Identity Federation.

**Architecture:** One always-on e2-micro VM in `us-central1` runs Caddy (auto-TLS) in front of a Docker container built from the existing `Dockerfile`. SQLite lives on a separate persistent disk; a systemd timer uploads daily backups to GCS. Secrets come from Secret Manager at boot. GitHub Actions builds and pushes images via WIF — no long-lived keys.

**Tech Stack:** Terraform 1.6+, Google Cloud (GCE, Artifact Registry, GCS, Secret Manager, IAM), Docker, Caddy v2, systemd, DuckDNS, GitHub Actions, pre-commit (detect-secrets, terraform fmt), `gh` CLI, `gcloud` CLI.

**Reference spec:** `docs/superpowers/specs/2026-05-06-deployment-design.md`

**Global conventions used throughout this plan:**
- `<PROJECT_ID>` = the GCP project ID (user picks, e.g. `jarvis-arampalli-prod`)
- `<SUB>` = the DuckDNS subdomain (user picks, e.g. `jarvis-arampalli`)
- `<USER>` = the GitHub username (e.g. `arampalli`) — used only in the repo name
- `<REGION>` = `us-central1` (hardcoded per design)
- `<ZONE>` = `us-central1-a`
- `<REPO>` = `jarvis` (Artifact Registry repo name and GitHub repo name)
- All Terraform commands run from `deploy/terraform/`
- All shell scripts use `#!/usr/bin/env bash` with `set -euo pipefail`

---

## Task 1: Scaffold the `deploy/` directory and pre-commit config

**Files:**
- Create: `deploy/terraform/.gitkeep`
- Create: `deploy/vm/.gitkeep`
- Create: `deploy/scripts/.gitkeep`
- Create: `.pre-commit-config.yaml`
- Create: `.secrets.baseline` (detect-secrets baseline)
- Modify: `.gitignore` (add Terraform-specific ignores)
- Modify: `Makefile` (add placeholder deploy section header)

- [ ] **Step 1: Create directory structure**

```bash
mkdir -p deploy/terraform deploy/vm deploy/scripts
touch deploy/terraform/.gitkeep deploy/vm/.gitkeep deploy/scripts/.gitkeep
```

- [ ] **Step 2: Extend `.gitignore`**

Append to `.gitignore`:

```
# Terraform — ignore local state, keep lockfile + .tf + tfvars.example committed
deploy/terraform/.terraform/
deploy/terraform/*.tfstate
deploy/terraform/*.tfstate.*
deploy/terraform/*.tfvars
deploy/terraform/*.tfvars.json
!deploy/terraform/terraform.tfvars.example

# Deploy-local artifacts
data/prod-snapshot.db
```

- [ ] **Step 3: Create `.pre-commit-config.yaml`**

```yaml
repos:
  - repo: https://github.com/Yelp/detect-secrets
    rev: v1.5.0
    hooks:
      - id: detect-secrets
        args: ['--baseline', '.secrets.baseline']
        exclude: '^(frontend/package-lock\.json|backend/uv\.lock|frontend/dist/)'
  - repo: https://github.com/antonbabenko/pre-commit-terraform
    rev: v1.96.1
    hooks:
      - id: terraform_fmt
```

- [ ] **Step 4: Generate the detect-secrets baseline**

```bash
pip install --user detect-secrets
detect-secrets scan --exclude-files 'frontend/package-lock\.json|backend/uv\.lock|frontend/dist/' > .secrets.baseline
```

Expected: `.secrets.baseline` is created. If any real secrets are flagged, fix them before proceeding.

- [ ] **Step 5: Add a deploy section header to the Makefile**

Append to `Makefile`:

```make

# ─────────────────────────── deploy ────────────────────────────
# Targets added incrementally across the deployment plan.
# See docs/superpowers/specs/2026-05-06-deployment-design.md

.PHONY: gcp-bootstrap tf-init tf-plan tf-apply tf-destroy deploy deploy-tag ssh logs status url db-backup db-restore db-pull secret-set secret-rotate-jwt

```

- [ ] **Step 6: Commit**

```bash
git add deploy/ .gitignore .pre-commit-config.yaml .secrets.baseline Makefile
git commit -m "chore(deploy): scaffold deploy directory and pre-commit config"
```

---

## Task 2: Bootstrap script — enable APIs and create TF state bucket

**Files:**
- Create: `deploy/scripts/bootstrap.sh`
- Modify: `Makefile` (add `gcp-bootstrap` target)

**Purpose:** One-time, runs before any `terraform apply`. Idempotent: safe to re-run.

- [ ] **Step 1: Create `deploy/scripts/bootstrap.sh`**

```bash
#!/usr/bin/env bash
# One-time GCP bootstrap: enable APIs and create the Terraform state bucket.
# Idempotent — safe to re-run.
set -euo pipefail

: "${PROJECT_ID:?PROJECT_ID env var is required}"
REGION="${REGION:-us-central1}"
TFSTATE_BUCKET="${PROJECT_ID}-tfstate"

echo "==> Setting active project: $PROJECT_ID"
gcloud config set project "$PROJECT_ID"

echo "==> Enabling required APIs (this takes ~1 minute)"
gcloud services enable \
  compute.googleapis.com \
  artifactregistry.googleapis.com \
  secretmanager.googleapis.com \
  iamcredentials.googleapis.com \
  sts.googleapis.com \
  cloudresourcemanager.googleapis.com \
  serviceusage.googleapis.com \
  storage.googleapis.com \
  billingbudgets.googleapis.com

echo "==> Ensuring Terraform state bucket gs://$TFSTATE_BUCKET exists"
if ! gcloud storage buckets describe "gs://$TFSTATE_BUCKET" >/dev/null 2>&1; then
  gcloud storage buckets create "gs://$TFSTATE_BUCKET" \
    --location="$REGION" \
    --uniform-bucket-level-access \
    --public-access-prevention
  gcloud storage buckets update "gs://$TFSTATE_BUCKET" --versioning
  echo "    created."
else
  echo "    already exists."
fi

echo ""
echo "==> Bootstrap complete."
echo "    Next: cd deploy/terraform && cp terraform.tfvars.example terraform.tfvars"
echo "    Then: edit terraform.tfvars and run \`make tf-init && make tf-apply\`"
```

- [ ] **Step 2: Make it executable**

```bash
chmod +x deploy/scripts/bootstrap.sh
```

- [ ] **Step 3: Add the `gcp-bootstrap` Makefile target**

Append to the Makefile deploy section:

```make
gcp-bootstrap:
	@[ -n "$(PROJECT_ID)" ] || (echo "Usage: make gcp-bootstrap PROJECT_ID=your-project-id"; exit 1)
	PROJECT_ID=$(PROJECT_ID) deploy/scripts/bootstrap.sh
```

- [ ] **Step 4: Dry-verify the script parses**

```bash
bash -n deploy/scripts/bootstrap.sh && echo "OK"
```

Expected: `OK`

- [ ] **Step 5: Commit**

```bash
git add deploy/scripts/bootstrap.sh Makefile
git commit -m "feat(deploy): bootstrap script for GCP APIs and tfstate bucket"
```

---

## Task 3: Terraform — providers, backend, variables

**Files:**
- Create: `deploy/terraform/main.tf`
- Create: `deploy/terraform/variables.tf`
- Create: `deploy/terraform/terraform.tfvars.example`
- Create: `deploy/terraform/backend.tf`

- [ ] **Step 1: Create `deploy/terraform/backend.tf`**

```hcl
terraform {
  required_version = ">= 1.6.0"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 5.40"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }

  backend "gcs" {
    # bucket set via `-backend-config=bucket=...` during `terraform init`
    prefix = "jarvis/terraform.tfstate"
  }
}
```

- [ ] **Step 2: Create `deploy/terraform/main.tf`**

```hcl
provider "google" {
  project = var.project_id
  region  = var.region
  zone    = var.zone
}

locals {
  name_prefix = "jarvis"
  labels = {
    app     = "jarvis"
    managed = "terraform"
  }
}
```

- [ ] **Step 3: Create `deploy/terraform/variables.tf`**

```hcl
variable "project_id" {
  description = "GCP project ID"
  type        = string
}

variable "region" {
  description = "GCP region (must be free-tier for e2-micro: us-west1, us-central1, us-east1)"
  type        = string
  default     = "us-central1"
}

variable "zone" {
  description = "GCP zone within the region"
  type        = string
  default     = "us-central1-a"
}

variable "duckdns_subdomain" {
  description = "DuckDNS subdomain (without the .duckdns.org suffix), e.g. 'jarvis-arampalli'"
  type        = string
}

variable "duckdns_token" {
  description = "DuckDNS API token from duckdns.org"
  type        = string
  sensitive   = true
}

variable "llm_api_key" {
  description = "LLM provider API key (DeepSeek or whichever model is configured)"
  type        = string
  sensitive   = true
}

variable "llm_model" {
  description = "LiteLLM model identifier"
  type        = string
  default     = "deepseek/deepseek-chat"
}

variable "github_owner" {
  description = "GitHub username or org that owns the jarvis repo"
  type        = string
}

variable "github_repo" {
  description = "GitHub repo name"
  type        = string
  default     = "jarvis"
}

variable "billing_account_id" {
  description = "GCP billing account ID (for the budget alert). Format: AAAAAA-BBBBBB-CCCCCC"
  type        = string
}

variable "budget_alert_email" {
  description = "Email to receive the $5/mo budget alert"
  type        = string
}

variable "data_disk_size_gb" {
  description = "Size of the persistent data disk in GB"
  type        = number
  default     = 10
}
```

- [ ] **Step 4: Create `deploy/terraform/terraform.tfvars.example`**

```hcl
# Copy to terraform.tfvars and fill in.
# This file is .gitignored — never commit real values.

project_id         = "jarvis-yourname-prod"
region             = "us-central1"
zone               = "us-central1-a"

duckdns_subdomain  = "jarvis-yourname"  # results in jarvis-yourname.duckdns.org
duckdns_token      = "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"

llm_api_key        = "sk-..."
llm_model          = "deepseek/deepseek-chat"

github_owner       = "yourname"
github_repo        = "jarvis"

billing_account_id = "AAAAAA-BBBBBB-CCCCCC"  # gcloud billing accounts list
budget_alert_email = "you@example.com"
```

- [ ] **Step 5: Commit**

```bash
git add deploy/terraform/backend.tf deploy/terraform/main.tf deploy/terraform/variables.tf deploy/terraform/terraform.tfvars.example
git commit -m "feat(deploy): terraform providers, backend, variables"
```

---

## Task 4: Terraform — IAM (service accounts only, WIF deferred)

**Files:**
- Create: `deploy/terraform/iam.tf`

**Why split:** WIF depends on `github_owner`/`github_repo` and on the service account existing first. The VM SA is needed by compute.tf. Create both SAs here; WIF provider comes in Task 10.

- [ ] **Step 1: Create `deploy/terraform/iam.tf`**

```hcl
# ─────────────── VM runtime service account ──────────────────────
resource "google_service_account" "jarvis_vm" {
  account_id   = "${local.name_prefix}-vm"
  display_name = "Jarvis VM runtime"
}

# ─────────────── GitHub Actions service account ──────────────────
resource "google_service_account" "github_actions" {
  account_id   = "${local.name_prefix}-gha"
  display_name = "Jarvis GitHub Actions deploy identity"
}

# GitHub Actions needs: push to Artifact Registry, SSH into VM, read project for gcloud.
resource "google_project_iam_member" "gha_ar_writer" {
  project = var.project_id
  role    = "roles/artifactregistry.writer"
  member  = "serviceAccount:${google_service_account.github_actions.email}"
}

resource "google_project_iam_member" "gha_compute_osadmin" {
  project = var.project_id
  role    = "roles/compute.osAdminLogin"
  member  = "serviceAccount:${google_service_account.github_actions.email}"
}

resource "google_project_iam_member" "gha_iap_tunnel" {
  project = var.project_id
  role    = "roles/iap.tunnelResourceAccessor"
  member  = "serviceAccount:${google_service_account.github_actions.email}"
}

# Allow GHA SA to impersonate itself for gcloud compute ssh
resource "google_service_account_iam_member" "gha_token_creator" {
  service_account_id = google_service_account.github_actions.name
  role               = "roles/iam.serviceAccountTokenCreator"
  member             = "serviceAccount:${google_service_account.github_actions.email}"
}
```

- [ ] **Step 2: Commit**

```bash
git add deploy/terraform/iam.tf
git commit -m "feat(deploy): terraform IAM — VM and GitHub Actions service accounts"
```

---

## Task 5: Terraform — Artifact Registry

**Files:**
- Create: `deploy/terraform/artifact_registry.tf`

- [ ] **Step 1: Create `deploy/terraform/artifact_registry.tf`**

```hcl
resource "google_artifact_registry_repository" "jarvis" {
  location      = var.region
  repository_id = "jarvis"
  format        = "DOCKER"
  description   = "Jarvis container images"

  # Keep the last 10 versions + the 'latest' tag, delete the rest.
  cleanup_policies {
    id     = "keep-latest"
    action = "KEEP"
    condition {
      tag_state    = "TAGGED"
      tag_prefixes = ["latest"]
    }
  }

  cleanup_policies {
    id     = "keep-recent"
    action = "KEEP"
    most_recent_versions {
      keep_count = 10
    }
  }

  cleanup_policies {
    id     = "delete-old"
    action = "DELETE"
    condition {
      older_than = "2592000s" # 30 days
    }
  }

  labels = local.labels
}

# VM SA pulls images
resource "google_artifact_registry_repository_iam_member" "vm_reader" {
  project    = google_artifact_registry_repository.jarvis.project
  location   = google_artifact_registry_repository.jarvis.location
  repository = google_artifact_registry_repository.jarvis.name
  role       = "roles/artifactregistry.reader"
  member     = "serviceAccount:${google_service_account.jarvis_vm.email}"
}
```

- [ ] **Step 2: Commit**

```bash
git add deploy/terraform/artifact_registry.tf
git commit -m "feat(deploy): terraform Artifact Registry with cleanup policies"
```

---

## Task 6: Terraform — Secret Manager

**Files:**
- Create: `deploy/terraform/secrets.tf`

- [ ] **Step 1: Create `deploy/terraform/secrets.tf`**

```hcl
# JWT_SECRET — generated inside Terraform; never seen by the human.
resource "random_password" "jwt_secret" {
  length  = 64
  special = false
}

locals {
  secrets = {
    JWT_SECRET        = random_password.jwt_secret.result
    LLM_API_KEY       = var.llm_api_key
    LLM_MODEL         = var.llm_model
    DUCKDNS_TOKEN     = var.duckdns_token
    DUCKDNS_SUBDOMAIN = var.duckdns_subdomain
  }
}

resource "google_secret_manager_secret" "jarvis" {
  for_each  = local.secrets
  secret_id = "jarvis-${lower(replace(each.key, "_", "-"))}"

  replication {
    auto {}
  }

  labels = local.labels
}

resource "google_secret_manager_secret_version" "jarvis" {
  for_each    = local.secrets
  secret      = google_secret_manager_secret.jarvis[each.key].id
  secret_data = each.value
}

# VM SA reads each secret
resource "google_secret_manager_secret_iam_member" "vm_accessor" {
  for_each  = local.secrets
  secret_id = google_secret_manager_secret.jarvis[each.key].id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.jarvis_vm.email}"
}
```

- [ ] **Step 2: Commit**

```bash
git add deploy/terraform/secrets.tf
git commit -m "feat(deploy): terraform Secret Manager entries"
```

---

## Task 7: Terraform — GCS backup bucket

**Files:**
- Create: `deploy/terraform/storage.tf`

- [ ] **Step 1: Create `deploy/terraform/storage.tf`**

```hcl
resource "google_storage_bucket" "backups" {
  name                        = "${var.project_id}-backups"
  location                    = var.region
  force_destroy               = false
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"

  versioning {
    enabled = true
  }

  lifecycle_rule {
    condition {
      age = 14 # days
    }
    action {
      type = "Delete"
    }
  }

  lifecycle_rule {
    condition {
      num_newer_versions = 14
    }
    action {
      type = "Delete"
    }
  }

  labels = local.labels
}

# VM SA writes backups.
resource "google_storage_bucket_iam_member" "vm_writer" {
  bucket = google_storage_bucket.backups.name
  role   = "roles/storage.objectUser"
  member = "serviceAccount:${google_service_account.jarvis_vm.email}"
}
```

- [ ] **Step 2: Commit**

```bash
git add deploy/terraform/storage.tf
git commit -m "feat(deploy): terraform GCS backup bucket with 14-day lifecycle"
```

---

## Task 8: VM assets — Caddyfile, systemd units, scripts, compose

**Files:**
- Create: `deploy/vm/Caddyfile.tmpl`
- Create: `deploy/vm/docker-compose.prod.yml`
- Create: `deploy/vm/jarvis.service`
- Create: `deploy/vm/jarvis-backup.service`
- Create: `deploy/vm/jarvis-backup.timer`
- Create: `deploy/vm/duckdns-update.service`
- Create: `deploy/vm/duckdns-update.timer`
- Create: `deploy/vm/backup.sh`
- Create: `deploy/vm/load-env.sh`
- Create: `deploy/vm/duckdns-update.sh`

**Why upfront:** cloud-init (next task) copies all of these onto the VM. Cleaner to write them once as standalone files than to inline them in YAML.

- [ ] **Step 1: Create `deploy/vm/Caddyfile.tmpl`**

```
{$DUCKDNS_SUBDOMAIN}.duckdns.org {
	encode gzip zstd

	reverse_proxy 127.0.0.1:8000 {
		header_up Host {host}
		header_up X-Real-IP {remote_host}
	}

	log {
		output file /var/log/caddy/access.log
		format console
	}
}
```

- [ ] **Step 2: Create `deploy/vm/docker-compose.prod.yml`**

```yaml
services:
  jarvis:
    image: ${IMAGE}
    restart: unless-stopped
    ports:
      - "127.0.0.1:8000:8000"
    volumes:
      - /mnt/data:/data
    env_file:
      - /etc/jarvis/.env
    environment:
      - DATABASE_URL=sqlite+aiosqlite:///data/jarvis.db
```

Note: port is bound to `127.0.0.1` — only Caddy (on the VM) can reach it. External traffic must go through Caddy's 443.

- [ ] **Step 3: Create `deploy/vm/jarvis.service`**

```ini
[Unit]
Description=Jarvis application (docker-compose)
Requires=docker.service
After=docker.service network-online.target
Wants=network-online.target

[Service]
Type=oneshot
RemainAfterExit=yes
WorkingDirectory=/opt/jarvis
EnvironmentFile=/etc/jarvis/image.env
ExecStartPre=/usr/bin/docker compose -f docker-compose.prod.yml pull
ExecStart=/usr/bin/docker compose -f docker-compose.prod.yml up -d
ExecStop=/usr/bin/docker compose -f docker-compose.prod.yml down
TimeoutStartSec=300

[Install]
WantedBy=multi-user.target
```

- [ ] **Step 4: Create `deploy/vm/jarvis-backup.service`**

```ini
[Unit]
Description=Jarvis SQLite backup to GCS
After=network-online.target

[Service]
Type=oneshot
ExecStart=/opt/jarvis/backup.sh
User=root
```

- [ ] **Step 5: Create `deploy/vm/jarvis-backup.timer`**

```ini
[Unit]
Description=Run Jarvis backup daily

[Timer]
OnCalendar=daily
Persistent=true
RandomizedDelaySec=30m

[Install]
WantedBy=timers.target
```

- [ ] **Step 6: Create `deploy/vm/duckdns-update.service`**

```ini
[Unit]
Description=Update DuckDNS A record with current public IP
After=network-online.target

[Service]
Type=oneshot
ExecStart=/opt/jarvis/duckdns-update.sh
EnvironmentFile=/etc/jarvis/.env
```

- [ ] **Step 7: Create `deploy/vm/duckdns-update.timer`**

```ini
[Unit]
Description=Refresh DuckDNS record every 5 minutes

[Timer]
OnBootSec=1min
OnUnitActiveSec=5min

[Install]
WantedBy=timers.target
```

- [ ] **Step 8: Create `deploy/vm/backup.sh`**

```bash
#!/usr/bin/env bash
# Back up /mnt/data/jarvis.db to GCS using sqlite3 .backup for a consistent snapshot.
set -euo pipefail

DB=/mnt/data/jarvis.db
BUCKET="$(cat /etc/jarvis/backup_bucket)"
STAMP="$(date -u +%Y-%m-%d)"
TMP="$(mktemp --suffix=.db)"

trap 'rm -f "$TMP"' EXIT

if [[ ! -f "$DB" ]]; then
  echo "No database at $DB yet; skipping backup."
  exit 0
fi

sqlite3 "$DB" ".backup $TMP"
gcloud storage cp "$TMP" "gs://${BUCKET}/${STAMP}.db"
echo "Backed up ${DB} -> gs://${BUCKET}/${STAMP}.db"
```

- [ ] **Step 9: Create `deploy/vm/load-env.sh`**

```bash
#!/usr/bin/env bash
# Fetch secrets from Secret Manager and write /etc/jarvis/.env.
# Runs at first boot AND before jarvis.service restarts (so rotation takes effect).
set -euo pipefail

ENV_FILE=/etc/jarvis/.env
TMP="$(mktemp)"
trap 'rm -f "$TMP"' EXIT

SECRETS=(
  "JWT_SECRET:jarvis-jwt-secret"
  "LLM_API_KEY:jarvis-llm-api-key"
  "LLM_MODEL:jarvis-llm-model"
  "DUCKDNS_TOKEN:jarvis-duckdns-token"
  "DUCKDNS_SUBDOMAIN:jarvis-duckdns-subdomain"
)

mkdir -p "$(dirname "$ENV_FILE")"

{
  for entry in "${SECRETS[@]}"; do
    key="${entry%%:*}"
    name="${entry##*:}"
    value="$(gcloud secrets versions access latest --secret="$name")"
    printf '%s=%s\n' "$key" "$value"
  done
} > "$TMP"

install -m 0600 "$TMP" "$ENV_FILE"
echo "Wrote $ENV_FILE ($(wc -l < "$ENV_FILE") entries)"
```

- [ ] **Step 10: Create `deploy/vm/duckdns-update.sh`**

```bash
#!/usr/bin/env bash
# Refresh the DuckDNS A record with the VM's current public IP.
# Auto-detects IP if none passed (DuckDNS responds with "OK" on success).
set -euo pipefail

: "${DUCKDNS_SUBDOMAIN:?}"
: "${DUCKDNS_TOKEN:?}"

response="$(curl -fsS "https://www.duckdns.org/update?domains=${DUCKDNS_SUBDOMAIN}&token=${DUCKDNS_TOKEN}&ip=")"

if [[ "$response" != "OK" ]]; then
  echo "DuckDNS update failed: $response" >&2
  exit 1
fi
```

- [ ] **Step 11: Make scripts executable**

```bash
chmod +x deploy/vm/backup.sh deploy/vm/load-env.sh deploy/vm/duckdns-update.sh
```

- [ ] **Step 12: Lint the shell scripts**

```bash
bash -n deploy/vm/backup.sh && bash -n deploy/vm/load-env.sh && bash -n deploy/vm/duckdns-update.sh && echo OK
```

Expected: `OK`.

- [ ] **Step 13: Commit**

```bash
git add deploy/vm/
git commit -m "feat(deploy): VM assets — Caddy, compose, systemd units, backup/env scripts"
```

---

## Task 9: Terraform — network, compute (VM + persistent disks + static IP)

**Files:**
- Create: `deploy/terraform/network.tf`
- Create: `deploy/terraform/compute.tf`

- [ ] **Step 1: Create `deploy/terraform/network.tf`**

```hcl
# Use the default VPC — we don't need a custom one for a single VM.
data "google_compute_network" "default" {
  name = "default"
}

resource "google_compute_firewall" "jarvis_ingress" {
  name    = "${local.name_prefix}-ingress"
  network = data.google_compute_network.default.self_link

  allow {
    protocol = "tcp"
    ports    = ["80", "443"]
  }

  source_ranges = ["0.0.0.0/0"]
  target_tags   = ["jarvis"]
}

# SSH via IAP tunnel only (no public SSH port open on 0.0.0.0/0).
resource "google_compute_firewall" "jarvis_ssh_iap" {
  name    = "${local.name_prefix}-ssh-iap"
  network = data.google_compute_network.default.self_link

  allow {
    protocol = "tcp"
    ports    = ["22"]
  }

  # IAP's published range for SSH tunneling.
  source_ranges = ["35.235.240.0/20"]
  target_tags   = ["jarvis"]
}

resource "google_compute_address" "jarvis" {
  name   = "${local.name_prefix}-ip"
  region = var.region
}
```

- [ ] **Step 2: Create `deploy/terraform/compute.tf`**

```hcl
# Dedicated disk for /data. Separate from boot disk so VM rebuilds don't wipe SQLite.
resource "google_compute_disk" "data" {
  name = "${local.name_prefix}-data"
  type = "pd-standard"
  size = var.data_disk_size_gb
  zone = var.zone

  labels = local.labels

  lifecycle {
    prevent_destroy = true
  }
}

locals {
  cloud_init = templatefile("${path.module}/../vm/cloud-init.yaml", {
    image_url         = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.jarvis.repository_id}/jarvis:latest"
    artifact_registry = "${var.region}-docker.pkg.dev"
    backup_bucket     = google_storage_bucket.backups.name
    caddyfile         = file("${path.module}/../vm/Caddyfile.tmpl")
    compose_file      = file("${path.module}/../vm/docker-compose.prod.yml")
    jarvis_service    = file("${path.module}/../vm/jarvis.service")
    backup_service    = file("${path.module}/../vm/jarvis-backup.service")
    backup_timer      = file("${path.module}/../vm/jarvis-backup.timer")
    duckdns_service   = file("${path.module}/../vm/duckdns-update.service")
    duckdns_timer     = file("${path.module}/../vm/duckdns-update.timer")
    backup_script     = file("${path.module}/../vm/backup.sh")
    load_env_script   = file("${path.module}/../vm/load-env.sh")
    duckdns_script    = file("${path.module}/../vm/duckdns-update.sh")
  })
}

resource "google_compute_instance" "jarvis" {
  name         = "${local.name_prefix}-vm"
  machine_type = "e2-micro"
  zone         = var.zone
  tags         = ["jarvis"]
  labels       = local.labels

  boot_disk {
    initialize_params {
      image = "debian-cloud/debian-12"
      size  = 10 # GB; within 30GB free-tier
      type  = "pd-standard"
    }
  }

  attached_disk {
    source      = google_compute_disk.data.self_link
    device_name = "jarvis-data"
    mode        = "READ_WRITE"
  }

  network_interface {
    network = data.google_compute_network.default.self_link
    access_config {
      nat_ip = google_compute_address.jarvis.address
    }
  }

  service_account {
    email  = google_service_account.jarvis_vm.email
    scopes = ["cloud-platform"]
  }

  metadata = {
    user-data         = local.cloud_init
    enable-oslogin    = "TRUE"
    block-project-ssh-keys = "TRUE"
  }

  allow_stopping_for_update = true
}
```

- [ ] **Step 3: Commit**

```bash
git add deploy/terraform/network.tf deploy/terraform/compute.tf
git commit -m "feat(deploy): terraform network, firewall, static IP, VM, data disk"
```

---

## Task 10: Terraform — cloud-init template

**Files:**
- Create: `deploy/vm/cloud-init.yaml`

**Why cloud-init is a Terraform template:** it needs to inject the specific AR URL, bucket name, and to inline all the systemd unit/script files into `write_files`. Using `templatefile()` in Terraform keeps the source files as standalone files on disk (lintable, editable in-place) while producing a single rendered user-data blob.

- [ ] **Step 1: Create `deploy/vm/cloud-init.yaml`**

```yaml
#cloud-config
# Jarvis VM first-boot orchestration. Idempotent.

package_update: true
package_upgrade: false

packages:
  - ca-certificates
  - curl
  - gnupg
  - jq
  - sqlite3
  - rsync

write_files:
  # Bucket name used by backup.sh
  - path: /etc/jarvis/backup_bucket
    content: "${backup_bucket}"
    permissions: "0644"

  # Artifact Registry hostname — docker-credential-gcloud is configured below
  - path: /etc/jarvis/image.env
    content: "IMAGE=${image_url}\n"
    permissions: "0644"

  # docker-compose.prod.yml
  - path: /opt/jarvis/docker-compose.prod.yml
    content: |
${indent(6, compose_file)}
    permissions: "0644"

  # Caddyfile
  - path: /etc/caddy/Caddyfile
    content: |
${indent(6, caddyfile)}
    permissions: "0644"

  # systemd units
  - path: /etc/systemd/system/jarvis.service
    content: |
${indent(6, jarvis_service)}
    permissions: "0644"

  - path: /etc/systemd/system/jarvis-backup.service
    content: |
${indent(6, backup_service)}
    permissions: "0644"

  - path: /etc/systemd/system/jarvis-backup.timer
    content: |
${indent(6, backup_timer)}
    permissions: "0644"

  - path: /etc/systemd/system/duckdns-update.service
    content: |
${indent(6, duckdns_service)}
    permissions: "0644"

  - path: /etc/systemd/system/duckdns-update.timer
    content: |
${indent(6, duckdns_timer)}
    permissions: "0644"

  # scripts
  - path: /opt/jarvis/backup.sh
    content: |
${indent(6, backup_script)}
    permissions: "0755"

  - path: /opt/jarvis/load-env.sh
    content: |
${indent(6, load_env_script)}
    permissions: "0755"

  - path: /opt/jarvis/duckdns-update.sh
    content: |
${indent(6, duckdns_script)}
    permissions: "0755"

runcmd:
  # ── 1. Install Docker ─────────────────────────────────────────────
  - install -m 0755 -d /etc/apt/keyrings
  - curl -fsSL https://download.docker.com/linux/debian/gpg | gpg --dearmor -o /etc/apt/keyrings/docker.gpg
  - chmod a+r /etc/apt/keyrings/docker.gpg
  - echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/debian bookworm stable" > /etc/apt/sources.list.d/docker.list
  - apt-get update
  - apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin

  # ── 2. Install Caddy ──────────────────────────────────────────────
  - curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  - curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' > /etc/apt/sources.list.d/caddy-stable.list
  - apt-get update
  - apt-get install -y caddy

  # ── 3. Ensure gcloud is present, then configure as Docker cred helper ─
  - |
    if ! command -v gcloud >/dev/null; then
      echo "deb [signed-by=/usr/share/keyrings/cloud.google.gpg] https://packages.cloud.google.com/apt cloud-sdk main" > /etc/apt/sources.list.d/google-cloud-sdk.list
      curl -fsSL https://packages.cloud.google.com/apt/doc/apt-key.gpg | gpg --dearmor -o /usr/share/keyrings/cloud.google.gpg
      apt-get update && apt-get install -y google-cloud-cli
    fi
  - gcloud --quiet auth configure-docker ${artifact_registry}

  # ── 4. Format (if needed) and mount the data disk ─────────────────
  - DISK=/dev/disk/by-id/google-jarvis-data
  - if ! blkid $DISK; then mkfs.ext4 -F $DISK; fi
  - mkdir -p /mnt/data
  - grep -q "^$DISK" /etc/fstab || echo "$DISK /mnt/data ext4 defaults,nofail 0 2" >> /etc/fstab
  - mount -a

  # ── 5. Populate /etc/jarvis/.env from Secret Manager ──────────────
  - /opt/jarvis/load-env.sh

  # ── 6. Enable and start services ──────────────────────────────────
  - systemctl daemon-reload
  - systemctl enable --now caddy.service
  - systemctl enable --now jarvis.service
  - systemctl enable --now jarvis-backup.timer
  - systemctl enable --now duckdns-update.timer

  # ── 7. Seed the DuckDNS record once, immediately ──────────────────
  - systemctl start duckdns-update.service
```

- [ ] **Step 2: Validate cloud-init YAML**

```bash
python3 -c "import yaml; yaml.safe_load(open('deploy/vm/cloud-init.yaml'))" && echo OK
```

Note: the `${...}` placeholders are Terraform template syntax, not YAML — they render before the VM sees it. The validation above will fail on them. Fix: run validation *after* rendering, which we do in Task 13 via `terraform plan`.

Instead, for a standalone syntax check:

```bash
# Strip ${...} tokens and re-validate
sed -E 's/\$\{[^}]+\}/PLACEHOLDER/g' deploy/vm/cloud-init.yaml | python3 -c "import sys, yaml; yaml.safe_load(sys.stdin)" && echo OK
```

Expected: `OK`.

- [ ] **Step 3: Commit**

```bash
git add deploy/vm/cloud-init.yaml
git commit -m "feat(deploy): cloud-init template that assembles VM from shipped assets"
```

---

## Task 11: Terraform — WIF, budget, outputs

**Files:**
- Create: `deploy/terraform/wif.tf`
- Create: `deploy/terraform/budget.tf`
- Create: `deploy/terraform/outputs.tf`

- [ ] **Step 1: Create `deploy/terraform/wif.tf`**

```hcl
resource "google_iam_workload_identity_pool" "github" {
  workload_identity_pool_id = "github-pool"
  display_name              = "GitHub Actions"
  description               = "OIDC federation for GitHub Actions"
}

resource "google_iam_workload_identity_pool_provider" "github" {
  workload_identity_pool_id          = google_iam_workload_identity_pool.github.workload_identity_pool_id
  workload_identity_pool_provider_id = "github-provider"
  display_name                       = "GitHub Provider"

  attribute_mapping = {
    "google.subject"       = "assertion.sub"
    "attribute.actor"      = "assertion.actor"
    "attribute.repository" = "assertion.repository"
    "attribute.ref"        = "assertion.ref"
  }

  # Only tokens from OUR repo, on the main branch, can swap for credentials.
  attribute_condition = "attribute.repository == \"${var.github_owner}/${var.github_repo}\" && attribute.ref == \"refs/heads/main\""

  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }
}

# Allow GitHub Actions OIDC tokens from our repo to impersonate the GHA SA.
resource "google_service_account_iam_member" "wif_binding" {
  service_account_id = google_service_account.github_actions.name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github.name}/attribute.repository/${var.github_owner}/${var.github_repo}"
}
```

- [ ] **Step 2: Create `deploy/terraform/budget.tf`**

```hcl
data "google_billing_account" "account" {
  billing_account = var.billing_account_id
}

resource "google_monitoring_notification_channel" "email" {
  display_name = "Jarvis budget alerts"
  type         = "email"
  labels = {
    email_address = var.budget_alert_email
  }
}

resource "google_billing_budget" "jarvis" {
  billing_account = data.google_billing_account.account.id
  display_name    = "Jarvis monthly budget"

  budget_filter {
    projects = ["projects/${var.project_id}"]
  }

  amount {
    specified_amount {
      currency_code = "USD"
      units         = "5"
    }
  }

  threshold_rules {
    threshold_percent = 0.5
  }
  threshold_rules {
    threshold_percent = 0.9
  }
  threshold_rules {
    threshold_percent = 1.0
  }

  all_updates_rule {
    monitoring_notification_channels = [google_monitoring_notification_channel.email.id]
    disable_default_iam_recipients   = true
  }
}
```

- [ ] **Step 3: Create `deploy/terraform/outputs.tf`**

```hcl
output "vm_name" {
  value = google_compute_instance.jarvis.name
}

output "vm_zone" {
  value = google_compute_instance.jarvis.zone
}

output "vm_public_ip" {
  value = google_compute_address.jarvis.address
}

output "url" {
  value = "https://${var.duckdns_subdomain}.duckdns.org"
}

output "artifact_registry_url" {
  value = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.jarvis.repository_id}"
}

output "backup_bucket" {
  value = google_storage_bucket.backups.name
}

output "github_actions_sa_email" {
  value = google_service_account.github_actions.email
}

output "wif_provider" {
  value = "projects/${data.google_project.current.number}/locations/global/workloadIdentityPools/${google_iam_workload_identity_pool.github.workload_identity_pool_id}/providers/${google_iam_workload_identity_pool_provider.github.workload_identity_pool_provider_id}"
}

data "google_project" "current" {
  project_id = var.project_id
}
```

- [ ] **Step 4: Commit**

```bash
git add deploy/terraform/wif.tf deploy/terraform/budget.tf deploy/terraform/outputs.tf
git commit -m "feat(deploy): terraform WIF, billing budget, outputs"
```

---

## Task 12: Makefile — terraform targets

**Files:**
- Modify: `Makefile`

- [ ] **Step 1: Append terraform targets to the Makefile deploy section**

```make
TFDIR := deploy/terraform

tf-init:
	@[ -n "$(PROJECT_ID)" ] || (echo "Usage: make tf-init PROJECT_ID=your-project-id"; exit 1)
	cd $(TFDIR) && terraform init -reconfigure \
	  -backend-config="bucket=$(PROJECT_ID)-tfstate"

tf-plan:
	cd $(TFDIR) && terraform plan

tf-apply:
	cd $(TFDIR) && terraform apply

# Default: tear down only the VM; keep data disk, bucket, secrets.
# Use `make tf-destroy FULL=1` to tear down everything (still respects prevent_destroy).
tf-destroy:
ifeq ($(FULL),1)
	cd $(TFDIR) && terraform destroy
else
	cd $(TFDIR) && terraform destroy -target=google_compute_instance.jarvis
endif
```

- [ ] **Step 2: Commit**

```bash
git add Makefile
git commit -m "feat(deploy): Makefile terraform targets (init/plan/apply/destroy)"
```

---

## Task 13: End-to-end Terraform dry-run

**Purpose:** Verify the Terraform is internally consistent *before* writing deploy/ops scripts that depend on its outputs.

- [ ] **Step 1: User creates GCP project and fills in `terraform.tfvars`**

Instructions for the human:

```
1. gcloud projects create jarvis-<you>-prod --name="Jarvis"
2. gcloud billing accounts list      # find the account ID
3. gcloud beta billing projects link jarvis-<you>-prod --billing-account=<ACCOUNT_ID>
4. gcloud auth application-default login
5. cp deploy/terraform/terraform.tfvars.example deploy/terraform/terraform.tfvars
6. Edit terraform.tfvars with real values
7. Sign up at duckdns.org, claim your subdomain, copy the token
```

- [ ] **Step 2: Bootstrap**

```bash
make gcp-bootstrap PROJECT_ID=jarvis-<you>-prod
```

Expected: APIs enabled, `gs://jarvis-<you>-prod-tfstate` bucket created.

- [ ] **Step 3: Terraform init**

```bash
make tf-init PROJECT_ID=jarvis-<you>-prod
```

Expected: `Terraform has been successfully initialized!`

- [ ] **Step 4: Terraform plan**

```bash
make tf-plan
```

Expected: plan shows `~22` resources to create (VM, disks, IP, 2× firewall, AR repo + 1 iam, 5× secret + 5× version + 5× iam, bucket + iam, 2× SA, 3+ iam bindings, WIF pool + provider + binding, notification channel, budget). No errors.

If there are errors, fix them and re-run plan. Do **not** proceed to apply until the plan is clean.

- [ ] **Step 5: Commit the lockfile**

```bash
git add deploy/terraform/.terraform.lock.hcl
git commit -m "chore(deploy): commit terraform provider lockfile"
```

Rationale: provider versions should be locked in VCS, but state should not — this is why `.gitignore` ignores `*.tfstate*` but not `.terraform.lock.hcl`.

---

## Task 14: First `terraform apply` and VM health check

**Purpose:** Actually create the infra. This is the biggest checkpoint in the plan.

- [ ] **Step 1: Apply**

```bash
make tf-apply
```

Review the plan, type `yes`. Takes ~3 minutes (mostly VM boot + cloud-init).

Expected: all 22ish resources created. Output shows `vm_public_ip`, `url`, `artifact_registry_url`, `backup_bucket`, `wif_provider`.

- [ ] **Step 2: Wait for cloud-init to finish**

```bash
# Cloud-init runs for ~2-4 minutes after the VM boots.
# Check status:
gcloud compute ssh jarvis-vm --zone=us-central1-a --tunnel-through-iap \
  --command="sudo cloud-init status --wait"
```

Expected: `status: done`.

- [ ] **Step 3: Verify services are running**

```bash
gcloud compute ssh jarvis-vm --zone=us-central1-a --tunnel-through-iap --command="
  systemctl is-active caddy jarvis docker &&
  systemctl list-timers jarvis-backup.timer duckdns-update.timer --no-pager &&
  ls -la /mnt/data &&
  ls -la /etc/jarvis/
"
```

Expected: caddy, jarvis, docker all `active`. Both timers scheduled. `/mnt/data` is mounted. `/etc/jarvis/.env` exists, owner root, mode 600.

Note: `jarvis.service` will fail the first time because no image has been pushed yet. That's expected — next task fixes it.

- [ ] **Step 4: Verify DuckDNS resolution**

```bash
dig +short <SUB>.duckdns.org
```

Expected: returns the VM's public IP (the one in Terraform outputs).

If DNS hasn't propagated yet, wait 1-2 minutes and retry.

---

## Task 15: Deploy script + first manual deploy

**Files:**
- Create: `deploy/scripts/deploy.sh`
- Modify: `Makefile` (add `deploy`, `deploy-tag`)

- [ ] **Step 1: Create `deploy/scripts/deploy.sh`**

```bash
#!/usr/bin/env bash
# Build + push + restart. Backbone of `make deploy`.
set -euo pipefail

cd "$(git rev-parse --show-toplevel)"

TFDIR=deploy/terraform
AR_URL="$(cd $TFDIR && terraform output -raw artifact_registry_url)"
VM_NAME="$(cd $TFDIR && terraform output -raw vm_name)"
VM_ZONE="$(cd $TFDIR && terraform output -raw vm_zone)"

TAG="${TAG:-$(git rev-parse --short HEAD)}"
IMAGE="${AR_URL}/jarvis:${TAG}"

# ── safety rails ──
if [[ -z "${ALLOW_DIRTY:-}" ]] && ! git diff-index --quiet HEAD --; then
  echo "Refusing to deploy a dirty tree. Commit or set ALLOW_DIRTY=1." >&2
  exit 1
fi

BRANCH="$(git rev-parse --abbrev-ref HEAD)"
if [[ -z "${ALLOW_BRANCH:-}" && "$BRANCH" != "main" ]]; then
  echo "Refusing to deploy from non-main branch '$BRANCH'. Set ALLOW_BRANCH=1 to override." >&2
  exit 1
fi

# ── build + push ──
echo "==> Building ${IMAGE}"
gcloud --quiet auth configure-docker "${AR_URL%%/*}" >/dev/null 2>&1 || true
docker buildx build --platform linux/amd64 -t "$IMAGE" -t "${AR_URL}/jarvis:latest" --push .

# ── restart on VM ──
echo "==> Restarting jarvis on ${VM_NAME}"
gcloud compute ssh "$VM_NAME" --zone="$VM_ZONE" --tunnel-through-iap \
  --command="sudo systemctl restart jarvis.service && sleep 3 && sudo systemctl status jarvis.service --no-pager"

# ── smoke test (Caddy may take ~30s to provision TLS on first-ever deploy) ──
URL="$(cd $TFDIR && terraform output -raw url)"
echo "==> Smoke test: ${URL}/api/health"
for i in $(seq 1 12); do
  if curl -fsS "${URL}/api/health" > /dev/null; then
    echo "    healthy."
    exit 0
  fi
  echo "    attempt $i/12 failed; retrying in 5s"
  sleep 5
done

echo "Smoke test failed after 12 attempts (60s)." >&2
exit 1
```

- [ ] **Step 2: Make executable**

```bash
chmod +x deploy/scripts/deploy.sh
```

- [ ] **Step 3: Add Makefile targets**

Append:

```make
deploy:
	deploy/scripts/deploy.sh

deploy-tag:
	@[ -n "$(TAG)" ] || (echo "Usage: make deploy-tag TAG=<sha>"; exit 1)
	ALLOW_DIRTY=1 ALLOW_BRANCH=1 TAG=$(TAG) deploy/scripts/deploy.sh
```

- [ ] **Step 4: Run first deploy**

```bash
make deploy
```

Expected:
- Image builds (first build is slow — maybe 5 min due to pip install).
- Image pushes to Artifact Registry.
- VM restarts jarvis.service.
- `curl https://<sub>.duckdns.org/api/health` returns 200.

- [ ] **Step 5: Verify in browser**

Open `https://<sub>.duckdns.org` in a browser.

Expected:
- Valid Let's Encrypt certificate (no warning).
- The Jarvis UI loads.

If Caddy hasn't yet provisioned the cert (first request takes 10-30s), wait and retry.

- [ ] **Step 6: Commit**

```bash
git add deploy/scripts/deploy.sh Makefile
git commit -m "feat(deploy): make deploy — build, push, restart, smoke test"
```

---

## Task 16: Operations scripts — ssh, logs, status, url

**Files:**
- Create: `deploy/scripts/ssh.sh`
- Modify: `Makefile`

- [ ] **Step 1: Create `deploy/scripts/ssh.sh`**

```bash
#!/usr/bin/env bash
set -euo pipefail
cd "$(git rev-parse --show-toplevel)/deploy/terraform"
VM="$(terraform output -raw vm_name)"
ZONE="$(terraform output -raw vm_zone)"
exec gcloud compute ssh "$VM" --zone="$ZONE" --tunnel-through-iap "$@"
```

- [ ] **Step 2: Make executable**

```bash
chmod +x deploy/scripts/ssh.sh
```

- [ ] **Step 3: Add Makefile targets**

Append:

```make
ssh:
	deploy/scripts/ssh.sh

logs:
	deploy/scripts/ssh.sh --command='sudo journalctl -u jarvis -f --no-pager'

status:
	deploy/scripts/ssh.sh --command='systemctl status caddy jarvis jarvis-backup.timer duckdns-update.timer --no-pager'

url:
	@cd deploy/terraform && terraform output -raw url && echo
```

- [ ] **Step 4: Smoke-test each target**

```bash
make url       # prints https://<sub>.duckdns.org
make status    # shows systemd status
make ssh       # opens interactive shell; exit back out
```

Expected: all three work.

- [ ] **Step 5: Commit**

```bash
git add deploy/scripts/ssh.sh Makefile
git commit -m "feat(deploy): ops helpers — make ssh, logs, status, url"
```

---

## Task 17: Backup ops — db-backup, db-restore, db-pull

**Files:**
- Create: `deploy/scripts/db-restore.sh`
- Create: `deploy/scripts/db-pull.sh`
- Modify: `Makefile`

- [ ] **Step 1: Create `deploy/scripts/db-restore.sh`**

```bash
#!/usr/bin/env bash
# Restore a specific backup from GCS into /mnt/data/jarvis.db on the VM.
# Usage: DATE=YYYY-MM-DD deploy/scripts/db-restore.sh
set -euo pipefail

: "${DATE:?Set DATE=YYYY-MM-DD}"

cd "$(git rev-parse --show-toplevel)/deploy/terraform"
BUCKET="$(terraform output -raw backup_bucket)"
VM="$(terraform output -raw vm_name)"
ZONE="$(terraform output -raw vm_zone)"

read -rp "Restore gs://${BUCKET}/${DATE}.db onto ${VM}? This OVERWRITES the current DB. [y/N] " yn
[[ "$yn" == "y" ]] || { echo "Aborted."; exit 1; }

gcloud compute ssh "$VM" --zone="$ZONE" --tunnel-through-iap --command="
  set -e
  sudo systemctl stop jarvis.service
  sudo gcloud storage cp gs://${BUCKET}/${DATE}.db /tmp/restore.db
  sudo mv /mnt/data/jarvis.db /mnt/data/jarvis.db.pre-restore-\$(date +%s) || true
  sudo mv /tmp/restore.db /mnt/data/jarvis.db
  sudo chown root:root /mnt/data/jarvis.db
  sudo systemctl start jarvis.service
"
echo "Restore complete. Previous DB saved as /mnt/data/jarvis.db.pre-restore-<ts>"
```

- [ ] **Step 2: Create `deploy/scripts/db-pull.sh`**

```bash
#!/usr/bin/env bash
# Download the latest production SQLite DB to ./data/prod-snapshot.db.
set -euo pipefail

cd "$(git rev-parse --show-toplevel)"
TFDIR=deploy/terraform
BUCKET="$(cd $TFDIR && terraform output -raw backup_bucket)"
LATEST="$(gcloud storage ls "gs://${BUCKET}/" | sort | tail -1)"

mkdir -p data
gcloud storage cp "$LATEST" data/prod-snapshot.db
echo "Downloaded $LATEST -> data/prod-snapshot.db"
```

- [ ] **Step 3: Make executable**

```bash
chmod +x deploy/scripts/db-restore.sh deploy/scripts/db-pull.sh
```

- [ ] **Step 4: Add Makefile targets**

Append:

```make
db-backup:
	deploy/scripts/ssh.sh --command='sudo systemctl start jarvis-backup.service && echo OK'

db-restore:
	@[ -n "$(DATE)" ] || (echo "Usage: make db-restore DATE=YYYY-MM-DD"; exit 1)
	DATE=$(DATE) deploy/scripts/db-restore.sh

db-pull:
	deploy/scripts/db-pull.sh
```

- [ ] **Step 5: Verify `make db-backup` works**

```bash
make db-backup
# Wait ~2 seconds, then check:
gcloud storage ls "gs://$(cd deploy/terraform && terraform output -raw backup_bucket)/"
```

Expected: the file `<today>.db` is present in the bucket.

- [ ] **Step 6: Commit**

```bash
git add deploy/scripts/db-restore.sh deploy/scripts/db-pull.sh Makefile
git commit -m "feat(deploy): db-backup, db-restore, db-pull helpers"
```

---

## Task 18: Secret management Makefile targets

**Files:**
- Modify: `Makefile`

- [ ] **Step 1: Append to Makefile**

```make
secret-set:
	@[ -n "$(KEY)" ] && [ -n "$(VALUE)" ] || (echo "Usage: make secret-set KEY=LLM_API_KEY VALUE=sk-..."; exit 1)
	@SECRET_NAME=jarvis-$$(echo $(KEY) | tr '[:upper:]_' '[:lower:]-'); \
	printf '%s' "$(VALUE)" | gcloud secrets versions add $$SECRET_NAME --data-file=- && \
	echo "Updated $$SECRET_NAME" && \
	deploy/scripts/ssh.sh --command='sudo /opt/jarvis/load-env.sh && sudo systemctl restart jarvis.service'

secret-rotate-jwt:
	@NEW=$$(openssl rand -hex 32); \
	printf '%s' "$$NEW" | gcloud secrets versions add jarvis-jwt-secret --data-file=- && \
	echo "Rotated JWT_SECRET. All existing sessions invalidated." && \
	deploy/scripts/ssh.sh --command='sudo /opt/jarvis/load-env.sh && sudo systemctl restart jarvis.service'
```

- [ ] **Step 2: Test `secret-set` with a no-op value**

```bash
# Re-set LLM_MODEL to its current value (harmless) to verify the pipeline.
make secret-set KEY=LLM_MODEL VALUE=deepseek/deepseek-chat
```

Expected: new version created, load-env runs, jarvis restarts.

- [ ] **Step 3: Commit**

```bash
git add Makefile
git commit -m "feat(deploy): secret-set and secret-rotate-jwt Makefile targets"
```

---

## Task 19: GitHub Actions — CI workflow

**Files:**
- Create: `.github/workflows/ci.yml`

- [ ] **Step 1: Create `.github/workflows/ci.yml`**

```yaml
name: CI

on:
  pull_request:
  push:
    branches: [main]

jobs:
  backend:
    runs-on: ubuntu-latest
    defaults:
      run:
        working-directory: backend
    steps:
      - uses: actions/checkout@v4

      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'
          cache: 'pip'

      - name: Install
        run: |
          python -m pip install --upgrade pip
          pip install -e ".[dev]"

      - name: Lint
        run: |
          ruff check .
          ruff format --check .

      - name: Test
        run: pytest -v

  frontend:
    runs-on: ubuntu-latest
    defaults:
      run:
        working-directory: frontend
    steps:
      - uses: actions/checkout@v4

      - uses: actions/setup-node@v4
        with:
          node-version: '20'
          cache: 'npm'
          cache-dependency-path: frontend/package-lock.json

      - name: Install
        run: npm ci

      - name: Lint
        run: npm run lint

      - name: Test
        run: npm test -- --run

      - name: Typecheck + Build
        run: npm run build
```

- [ ] **Step 2: Commit**

```bash
git add .github/workflows/ci.yml
git commit -m "ci: lint, test, and build on PR and push"
```

---

## Task 20: GitHub Actions — deploy workflow

**Files:**
- Create: `.github/workflows/deploy.yml`

- [ ] **Step 1: Create `.github/workflows/deploy.yml`**

```yaml
name: Deploy

on:
  workflow_run:
    workflows: [CI]
    types: [completed]
    branches: [main]
  workflow_dispatch:

concurrency:
  group: deploy
  cancel-in-progress: false

jobs:
  deploy:
    runs-on: ubuntu-latest
    if: ${{ github.event_name == 'workflow_dispatch' || github.event.workflow_run.conclusion == 'success' }}

    permissions:
      contents: read
      id-token: write

    steps:
      - uses: actions/checkout@v4

      - name: Authenticate to GCP via WIF
        id: auth
        uses: google-github-actions/auth@v2
        with:
          workload_identity_provider: ${{ vars.GCP_WIF_PROVIDER }}
          service_account: ${{ vars.GCP_GHA_SA }}

      - name: Set up gcloud
        uses: google-github-actions/setup-gcloud@v2

      - name: Configure Docker for Artifact Registry
        run: gcloud --quiet auth configure-docker ${{ vars.GCP_REGION }}-docker.pkg.dev

      - name: Set up Docker Buildx
        uses: docker/setup-buildx-action@v3

      - name: Build and push
        uses: docker/build-push-action@v5
        with:
          context: .
          platforms: linux/amd64
          push: true
          tags: |
            ${{ vars.GCP_REGION }}-docker.pkg.dev/${{ vars.GCP_PROJECT_ID }}/jarvis/jarvis:${{ github.sha }}
            ${{ vars.GCP_REGION }}-docker.pkg.dev/${{ vars.GCP_PROJECT_ID }}/jarvis/jarvis:latest

      - name: Restart VM service
        run: |
          gcloud compute ssh ${{ vars.GCP_VM_NAME }} \
            --zone=${{ vars.GCP_VM_ZONE }} \
            --tunnel-through-iap \
            --command='sudo systemctl restart jarvis.service'

      - name: Smoke test
        run: |
          for i in 1 2 3 4 5 6; do
            if curl -fsS "${{ vars.JARVIS_URL }}/api/health"; then
              echo "Healthy."
              exit 0
            fi
            echo "Attempt $i failed, retrying in 10s"
            sleep 10
          done
          exit 1
```

- [ ] **Step 2: Commit**

```bash
git add .github/workflows/deploy.yml
git commit -m "ci: deploy workflow via Workload Identity Federation"
```

---

## Task 21: Push to GitHub + configure repo variables

**Purpose:** Create the GitHub repo, push code, wire repo variables. No Actions secrets needed (WIF handles auth).

- [ ] **Step 1: Create private repo**

```bash
gh auth status || gh auth login
gh repo create jarvis --private --source=. --description="Personal AI life coach"
```

Expected: repo created at `github.com/<you>/jarvis`.

- [ ] **Step 2: Push**

```bash
git push -u origin main
```

- [ ] **Step 3: Read Terraform outputs into shell vars**

```bash
cd deploy/terraform
GCP_PROJECT_ID=$(grep '^project_id' terraform.tfvars | awk -F\" '{print $2}')
GCP_REGION=$(grep '^region' terraform.tfvars | awk -F\" '{print $2}')
GCP_VM_NAME=$(terraform output -raw vm_name)
GCP_VM_ZONE=$(terraform output -raw vm_zone)
GCP_WIF_PROVIDER=$(terraform output -raw wif_provider)
GCP_GHA_SA=$(terraform output -raw github_actions_sa_email)
JARVIS_URL=$(terraform output -raw url)
cd -
```

- [ ] **Step 4: Set repo variables**

```bash
gh variable set GCP_PROJECT_ID   --body "$GCP_PROJECT_ID"
gh variable set GCP_REGION       --body "$GCP_REGION"
gh variable set GCP_VM_NAME      --body "$GCP_VM_NAME"
gh variable set GCP_VM_ZONE      --body "$GCP_VM_ZONE"
gh variable set GCP_WIF_PROVIDER --body "$GCP_WIF_PROVIDER"
gh variable set GCP_GHA_SA       --body "$GCP_GHA_SA"
gh variable set JARVIS_URL       --body "$JARVIS_URL"
```

- [ ] **Step 5: Verify**

```bash
gh variable list
```

Expected: all 7 variables set with the right values. None of these are secrets — they're safe to log.

- [ ] **Step 6: Trigger a deploy to validate**

```bash
gh workflow run Deploy
gh run watch
```

Expected: deploy job completes successfully. Visit `https://<sub>.duckdns.org` — site loads.

- [ ] **Step 7: Set up branch protection**

```bash
gh api -X PUT "repos/<you>/jarvis/branches/main/protection" --input - <<'EOF'
{
  "required_status_checks": { "strict": false, "contexts": ["backend", "frontend"] },
  "enforce_admins": false,
  "required_pull_request_reviews": null,
  "restrictions": null,
  "allow_force_pushes": false,
  "allow_deletions": false
}
EOF
```

Expected: `main` is now protected; CI must pass before merges.

---

## Task 22: Install pre-commit hooks locally

**Files:** none changed in repo (hook is installed in `.git/hooks/`).

- [ ] **Step 1: Install pre-commit**

```bash
pip install --user pre-commit
pre-commit install
```

Expected: `pre-commit installed at .git/hooks/pre-commit`.

- [ ] **Step 2: Run against all files once**

```bash
pre-commit run --all-files
```

Expected: no new findings (baseline already accepts all current state). If detect-secrets flags anything new, it's a real finding — investigate.

---

## Task 23: Document the deploy workflow

**Files:**
- Modify: `CLAUDE.md` (add a "Deployment" section)
- Create: `deploy/README.md`

- [ ] **Step 1: Append to `CLAUDE.md`**

Add under "## Useful Commands":

```markdown

## Deployment
- Production URL: `make url`
- Deploy: push to main (CI will deploy) or `make deploy` locally
- Logs: `make logs`
- Shell: `make ssh`
- Backup now: `make db-backup`
- Full design: `docs/superpowers/specs/2026-05-06-deployment-design.md`
- Full plan (what was implemented): `docs/superpowers/plans/2026-05-06-deployment.md`
```

- [ ] **Step 2: Create `deploy/README.md`**

```markdown
# Jarvis Deployment

One-page operator's reference. See the design spec for rationale:
`docs/superpowers/specs/2026-05-06-deployment-design.md`

## First time

```bash
# 1. Create GCP project, link billing, auth
gcloud projects create jarvis-<you>-prod
gcloud beta billing projects link jarvis-<you>-prod --billing-account=<ID>
gcloud auth application-default login

# 2. Sign up at duckdns.org, grab subdomain + token

# 3. Fill in tfvars
cp deploy/terraform/terraform.tfvars.example deploy/terraform/terraform.tfvars
$EDITOR deploy/terraform/terraform.tfvars

# 4. Bootstrap + apply
make gcp-bootstrap PROJECT_ID=jarvis-<you>-prod
make tf-init       PROJECT_ID=jarvis-<you>-prod
make tf-apply

# 5. First deploy
make deploy

# 6. Open the URL
make url
```

## Day to day

| Task | Command |
|------|---------|
| Deploy main | push to main (CI auto-deploys) or `make deploy` |
| Rollback    | `make deploy-tag TAG=<short-sha>` |
| SSH         | `make ssh` |
| Tail logs   | `make logs` |
| Health      | `curl $(make url)/api/health` |
| Backup now  | `make db-backup` |
| Restore     | `make db-restore DATE=2026-05-05` |
| Local copy of prod DB | `make db-pull` |
| Rotate JWT  | `make secret-rotate-jwt` |
| Set secret  | `make secret-set KEY=LLM_API_KEY VALUE=sk-...` |

## Tear down

```bash
# VM only (keeps data disk, bucket, secrets — rebuild VM later)
make tf-destroy

# Everything
make tf-destroy FULL=1
# Data disk is prevent_destroy=true; to really delete it, remove that
# lifecycle block in compute.tf first.
```
```

- [ ] **Step 3: Commit**

```bash
git add CLAUDE.md deploy/README.md
git commit -m "docs(deploy): add deployment section to CLAUDE.md and deploy/README.md"
git push
```

---

## Self-review checklist (run after completing all tasks above)

- [ ] `https://<sub>.duckdns.org` loads over HTTPS with a valid cert.
- [ ] Register a user, log in, create a task — persists across `make ssh`-`sudo systemctl restart jarvis`.
- [ ] `make db-backup` puts a fresh file in the backup bucket.
- [ ] Push a trivial change to `main` → CI runs → Deploy runs → site updates.
- [ ] `make deploy-tag TAG=<prior-sha>` successfully rolls back.
- [ ] Billing dashboard shows the project under $5/mo projected spend.
- [ ] `gh variable list` has 7 variables, no secrets.
- [ ] `pre-commit run --all-files` is clean.

---

## Spec coverage check

| Spec section | Implemented by |
|---|---|
| Single e2-micro VM in us-central1 | Task 9 |
| DuckDNS + Caddy auto-TLS | Tasks 8, 10 (Caddyfile + cloud-init) |
| Separate persistent disk, prevent_destroy | Task 9 |
| Daily GCS backups with 14-day lifecycle | Tasks 7, 8 (bucket + timer/script) |
| Secret Manager for JWT/LLM/DuckDNS | Tasks 6, 8 (secrets + load-env.sh) |
| Workload Identity Federation (no JSON keys) | Tasks 4, 11, 20, 21 |
| Both `make deploy` and GHA deploy | Tasks 15, 20 |
| `gcp-bootstrap` one-time setup | Task 2 |
| Makefile surface (all targets from spec §Makefile) | Tasks 12, 15, 16, 17, 18 |
| Private GitHub repo with branch protection | Task 21 |
| Pre-commit: detect-secrets + terraform fmt | Tasks 1, 22 |
| $5/mo billing alert | Task 11 |
| Rollback via `make deploy-tag` | Task 15 |
| DB restore via `make db-restore DATE=...` | Task 17 |

**Open questions from spec § Open questions:**
1. Healthcheck endpoint: verified during planning — `GET /api/health` already exists in `backend/app/main.py:86`. `deploy.sh` and `deploy.yml` use this path.
2. First-user bootstrap / lockdown: explicitly out of scope for this plan; captured as a follow-up.
