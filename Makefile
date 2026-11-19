.PHONY: setup dev dev-backend dev-frontend test test-backend test-backend-serial test-frontend e2e-staging e2e-explore docs-gen docs-check docs-drift docs-dev docs-build test-harness lint lint-frontend typecheck format db-migrate db-reset eval-tools map clean docker-build docker-run

# Frontend commands must run on the Node version pinned in .nvmrc (Node 24).
# `make` runs recipes in a fresh non-interactive shell that never sources nvm,
# so resolve it here: source nvm and switch when available, otherwise fall back
# to whatever `node` is on PATH.
NODE = export NVM_DIR="$${NVM_DIR:-$$HOME/.nvm}"; if [ -s "$$NVM_DIR/nvm.sh" ]; then . "$$NVM_DIR/nvm.sh"; nvm use >/dev/null 2>&1; fi;

setup:
	cd backend && uv sync --extra dev && uv run pre-commit install
	$(NODE) cd frontend && npm install

dev:
	( trap 'kill 0' INT TERM EXIT; $(MAKE) dev-backend & $(MAKE) dev-frontend & wait )

dev-backend:
	cd backend && uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

dev-frontend:
	$(NODE) cd frontend && npm run dev

test:
	$(MAKE) test-backend
	$(MAKE) test-frontend

test-backend:
	cd backend && uv run pytest -v -n auto --dist loadscope

# Serial run for debugging order-dependent failures.
test-backend-serial:
	cd backend && uv run pytest -v

test-frontend:
	$(NODE) cd frontend && npm test -- --run

# Journey specs against staging (never prod: the Playwright config refuses it).
# Reads credentials from frontend/e2e/.env.e2e.local, or E2E_EMAIL/E2E_PASSWORD.
e2e-staging:
	$(NODE) cd frontend && npx playwright test

# Throwaway exploration spec in its own headless browser:
#   make e2e-explore SPEC=<path to s<N>.spec.ts> MISSION=<missionDir>
e2e-explore:
	@test -n "$(SPEC)" -a -n "$(MISSION)" || { echo "usage: make e2e-explore SPEC=<spec> MISSION=<missionDir>"; exit 2; }
	$(NODE) cd frontend && npm run explore -- "$(abspath $(SPEC))" --mission "$(abspath $(MISSION))"

# Product docs site (docs-site/, served at docs.jarvis-assist.help). Code wins over docs.
DOCS_PY = uv run --project backend python
docs-gen:  ## regenerate "What you can ask Jarvis" from coverage.py
	$(DOCS_PY) scripts/docs/gen_capabilities.py

docs-check:  ## generated page is current + docs script tests
	$(DOCS_PY) scripts/docs/gen_capabilities.py --check
	$(DOCS_PY) -m unittest discover -s scripts/docs -p 'test_*.py'

docs-drift:  ## pages whose covered code changed: make docs-drift SINCE=<sha> [MISSION=<mission-dir>] (default origin/main)
	$(DOCS_PY) scripts/docs/check_drift.py --since $(or $(SINCE),origin/main) --uncovered $(if $(MISSION),--paths-from $(MISSION)/mission.json)

docs-dev:
	$(NODE) cd docs-site && npm ci && npm run dev

docs-build:
	$(NODE) cd docs-site && npm ci && npm run build

# Harness tooling tests: loop plan checker and guard hooks.
test-harness:
	node --test "scripts/loop/*.test.mjs" "scripts/hooks/*.test.mjs"

lint:
	cd backend && uv run ruff check . && uv run ruff format --check .
	$(MAKE) lint-frontend

lint-frontend:
	$(NODE) cd frontend && npm run lint && npm run typecheck

typecheck:
	$(NODE) cd frontend && npm run typecheck

format:
	cd backend && uv run ruff check --fix . && uv run ruff format .
	$(NODE) cd frontend && npm run format

db-migrate:
	cd backend && uv run alembic upgrade head

# Tool-selection eval for the Assistant's tool surface (#304). Offline by
# default: it validates the sanitized seed and reports step-one coverage with no
# network. Live mode is opt-in and costs real API calls:
#   JARVIS_EVAL_LIVE=1 make eval-tools ARGS=--live
eval-tools:
	cd backend && uv run python scripts/eval/tool_selection.py $(ARGS)

db-reset:
	rm -f data/jarvis.db
	mkdir -p data
	$(MAKE) db-migrate

# Read-only orientation map: doc sizes, largest files, recent churn, ADR index.
map:
	bash scripts/repo-map.sh

# Prune orphaned Python caches. Safe and idempotent: find handles the
# no-match case, and `rm -rf` is a no-op when the paths are already gone.
clean:
	find backend -type d -name __pycache__ -prune -exec rm -rf {} +
	rm -rf backend/.pytest_cache backend/.ruff_cache

# ─────────────────────────── deploy ────────────────────────────
# Deployment targets.
#
# Production runs on the Azure VM (deploy/azure, scripts deploy/scripts/azure-*);
# the GCP VM (deploy/terraform) runs only staging. The unprefixed operator targets
# (ssh, logs, status, url, db-*) reach production; staging-* targets reach the GCP
# VM. See deploy/README.md.

# Public URLs (each VM's Caddy serves its own; DNS is at GoDaddy).
PROD_URL ?= https://jarvis-assist.help
STAGING_URL ?= https://staging.jarvis-assist.help

.PHONY: gcp-bootstrap tf-init tf-plan tf-apply tf-destroy deploy deploy-prod deploy-tag staging-setup sync-vm caddy-deploy unit-deploy \
	ssh logs status url db-backup db-restore db-pull secret-set secret-rotate-jwt \
	staging-ssh staging-logs staging-logs-cloud staging-status staging-url staging-prune-dry staging-prune

# Which environment `make deploy` targets. Staging is the safe default; use
# `make deploy-prod` (or ENV=prod) for production.
ENV ?= staging

gcp-bootstrap:
	@[ -n "$(PROJECT_ID)" ] || (echo "Usage: make gcp-bootstrap PROJECT_ID=your-project-id"; exit 1)
	PROJECT_ID=$(PROJECT_ID) deploy/scripts/bootstrap.sh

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
deploy:
	ENV=$(ENV) deploy/scripts/deploy.sh

# Explicit production deploy from the current main checkout (emergencies).
deploy-prod:
	ENV=prod deploy/scripts/deploy.sh

# Redeploy an image that was already built and pushed (rollback path).
deploy-tag:
	@[ -n "$(TAG)" ] || (echo "Usage: make deploy-tag TAG=<sha-or-tag>"; exit 1)
	ALLOW_DIRTY=1 ALLOW_BRANCH=1 ENV=prod PROMOTE_ONLY=1 TAG=$(TAG) deploy/scripts/deploy.sh

# Install/refresh the staging service on the production VM (idempotent).
staging-setup:
	deploy/scripts/staging-setup.sh

# Install/refresh the VM's systemd units and env loaders. No units are
# restarted; changes take effect on the next deploy (or an explicit restart).
sync-vm:
	deploy/scripts/sync-vm.sh

# Push deploy/vm/Caddyfile.tmpl to the GCP (staging) VM and reload Caddy gracefully.
# cloud-init only runs on first boot, so Caddyfile changes need this target to take effect.
caddy-deploy:
	gcloud compute scp deploy/vm/Caddyfile.tmpl \
	  $$(cd $(TFDIR) && terraform output -raw vm_name):/tmp/Caddyfile.tmpl \
	  --zone=$$(cd $(TFDIR) && terraform output -raw vm_zone) --tunnel-through-iap
	deploy/scripts/staging-ssh.sh --command='sudo install -m 0644 /tmp/Caddyfile.tmpl /etc/caddy/Caddyfile && sudo caddy validate --config /etc/caddy/Caddyfile --envfile /etc/jarvis/.env && sudo systemctl reload caddy && sudo systemctl status caddy --no-pager | head -20'

# Push deploy/vm/jarvis.service to the GCP (staging) VM and daemon-reload. GCP
# production is disabled since the Azure cutover; this only keeps the rollback
# unit current. The Azure VM's files are refreshed with `make azure-bootstrap`.
# cloud-init only runs on first boot, so unit-file changes need this target to take effect.
unit-deploy:
	gcloud compute scp deploy/vm/jarvis.service \
	  $$(cd $(TFDIR) && terraform output -raw vm_name):/tmp/jarvis.service \
	  --zone=$$(cd $(TFDIR) && terraform output -raw vm_zone) --tunnel-through-iap
	deploy/scripts/staging-ssh.sh --command='sudo install -m 0644 /tmp/jarvis.service /etc/systemd/system/jarvis.service && sudo systemctl daemon-reload && sudo systemctl show jarvis.service -p TimeoutStartUSec -p ExecStartPre -p ExecStart'

# ── production (Azure VM) ──
# Interactive shell, or one command: make ssh CMD='sudo docker ps'
ssh:
	@SSH_COMMAND='$(SQ_CMD)' deploy/scripts/ssh.sh

# Last LINES (default 200) of a unit's journal, then follow; FOLLOW=0 to stop
# after printing, UNIT=caddy for another unit. App tracebacks are in the
# container log: make ssh CMD='sudo docker logs jarvis-jarvis-1 --since 30m'
logs:
	UNIT=$(UNIT) FOLLOW=$(FOLLOW) LINES=$(LINES) deploy/scripts/azure-logs.sh

# Read-only: units, container, timers, disk, memory, pinned image, local health.
status:
	deploy/scripts/azure-status.sh

url:
	@echo $(PROD_URL)

db-backup:
	deploy/scripts/azure-backup.sh

db-restore:
	DATE=$(DATE) LATEST=$(LATEST) deploy/scripts/azure-db-restore.sh

# Consistent snapshot of the live DB -> ./data/prod-snapshot.db (read-only for prod).
db-pull:
	deploy/scripts/db-pull.sh

# ── staging (GCP VM) ──
# Interactive shell, or one command: make staging-ssh CMD='sudo docker ps'
staging-ssh:
	@deploy/scripts/staging-ssh.sh $(if $(CMD),--command='$(SQ_CMD)')

staging-logs:
	deploy/scripts/staging-ssh.sh --command='sudo journalctl -u jarvis-staging -f --no-pager'

# Read staging container logs from Cloud Logging (no SSH needed; the GCP VM
# uses the gcplogs driver, Azure does not). Override LINES (default 100) or
# SINCE (default 1h, e.g. 24h, 7d). Pre-cutover production logs: SERVICE=jarvis.
staging-logs-cloud:
	@PROJECT=$$(cd $(TFDIR) && terraform output -raw project_id); \
	gcloud logging read 'logName=~"gcplogs-docker-driver" AND jsonPayload.container.metadata.service="$(or $(SERVICE),jarvis-staging)"' \
	  --project=$$PROJECT --limit=$${LINES:-100} --freshness=$${SINCE:-1h} \
	  --format='value(timestamp,jsonPayload.message)' --order=asc

staging-status:
	deploy/scripts/staging-ssh.sh --command='systemctl status caddy jarvis-staging --no-pager'

staging-url:
	@echo $(STAGING_URL)

# Show what's on the GCP VM disk: docker usage summary + image list. (The Azure
# VM prunes its own images daily via jarvis-prune.timer.)
staging-prune-dry:
	deploy/scripts/staging-ssh.sh --command='df -h / && echo --- && sudo docker system df && echo --- && sudo docker image ls --format "table {{.Repository}}\t{{.Tag}}\t{{.Size}}\t{{.CreatedSince}}"'

# Reclaim GCP VM disk by deleting all images not in use by a running container.
# Safe: docker refuses to prune an image that's currently in use.
staging-prune:
	deploy/scripts/staging-ssh.sh --command='sudo docker image prune -af && sudo docker system df && df -h /'

# Quote a secret value for the shell. `$(value ...)` reads the command-line
# value verbatim — `$(VALUE)` would make make expand `$` and backticks itself —
# and the subst escapes single quotes so the result can sit inside the
# single-quoted shell word in the recipe.
SECRET_SQ := '
SECRET_VALUE = $(subst $(SECRET_SQ),$(SECRET_SQ)\$(SECRET_SQ)$(SECRET_SQ),$(value VALUE))
# Same quoting for the remote command of `make ssh CMD=...`.
SQ_CMD = $(subst $(SECRET_SQ),$(SECRET_SQ)\$(SECRET_SQ)$(SECRET_SQ),$(value CMD))

# Set or rotate a secret, then re-render the production env on the Azure VM and
# restart the app (azure-env-push + azure-restart). Staging reads Secret Manager
# itself on its next restart or deploy.
# If the Secret Manager secret does not exist yet it is created first and the
# VM service account is granted access to it: Terraform only binds the secrets
# it manages itself, so a manually created SMTP secret would otherwise be
# invisible to /opt/jarvis/load-env.sh. The binding is idempotent, so existing
# secrets keep the old path (new version, restart) plus a harmless re-grant.
# VALUE is passed verbatim, including `$`, spaces, backticks and quotes (but
# not newlines): e.g. make secret-set KEY=SMTP_PASSWORD VALUE='p@ss$word'
secret-set:
	@[ -n '$(KEY)' ] && [ -n '$(SECRET_VALUE)' ] || (echo "Usage: make secret-set KEY=LLM_API_KEY VALUE=sk-..."; exit 1)
	@SECRET_NAME=jarvis-$$(echo '$(KEY)' | tr '[:upper:]_' '[:lower:]-'); \
	if ! gcloud secrets describe $$SECRET_NAME >/dev/null 2>&1; then \
	  gcloud secrets create $$SECRET_NAME --replication-policy=automatic >/dev/null && \
	  echo "Created $$SECRET_NAME"; \
	fi; \
	VM_SA=$$(gcloud compute instances describe "$$(cd deploy/terraform && terraform output -raw vm_name)" \
	  --zone="$$(cd deploy/terraform && terraform output -raw vm_zone)" \
	  --format='value(serviceAccounts[0].email)'); \
	if [ -n "$$VM_SA" ]; then \
	  gcloud secrets add-iam-policy-binding $$SECRET_NAME \
	    --member="serviceAccount:$$VM_SA" \
	    --role="roles/secretmanager.secretAccessor" >/dev/null && \
	  echo "Granted secretAccessor on $$SECRET_NAME to $$VM_SA"; \
	fi; \
	printf '%s' '$(SECRET_VALUE)' | gcloud secrets versions add $$SECRET_NAME --data-file=- && \
	echo "Updated $$SECRET_NAME" && \
	deploy/scripts/azure-env-push.sh && deploy/scripts/azure-restart.sh

secret-rotate-jwt:
	@NEW=$$(openssl rand -hex 32); \
	printf '%s' "$$NEW" | gcloud secrets versions add jarvis-jwt-secret --data-file=- && \
	echo "Rotated JWT_SECRET. All existing sessions invalidated." && \
	deploy/scripts/azure-env-push.sh && deploy/scripts/azure-restart.sh

# ────────────────────────── Azure production ─────────────────────────
# Production runs on an Azure free-account VM in India; staging stays on the
# existing GCP e2-micro. Full procedure + rollback: docs/runbook/production-azure.md.
# The unprefixed ssh/logs/status/db-* targets above call these same scripts.

.PHONY: azure-preflight azure-init azure-plan azure-apply azure-destroy azure-output \
	azure-ssh azure-status azure-health azure-logs azure-restart azure-backup \
	azure-bootstrap azure-env-push azure-deploy azure-db-migrate azure-db-restore \
	azure-cutover-verify azure-cutover-finalize azure-rollback

AZURE_TFDIR := deploy/azure

azure-preflight:
	deploy/scripts/azure-preflight.sh $(ARGS)

azure-init:
	cd $(AZURE_TFDIR) && terraform init

# Requires deploy/azure/terraform.tfvars (the wizard writes it; see the example).
azure-plan:
	cd $(AZURE_TFDIR) && terraform plan

azure-apply:
	cd $(AZURE_TFDIR) && terraform apply

# Data disk has prevent_destroy; remove that block first if you truly mean it.
azure-destroy:
	cd $(AZURE_TFDIR) && terraform destroy

azure-output:
	@cd $(AZURE_TFDIR) && terraform output

azure-ssh:
	deploy/scripts/azure-ssh.sh

azure-status:
	deploy/scripts/azure-status.sh

azure-health:
	deploy/scripts/azure-health.sh

azure-logs:
	UNIT=$(UNIT) FOLLOW=$(FOLLOW) LINES=$(LINES) deploy/scripts/azure-logs.sh

azure-restart:
	deploy/scripts/azure-restart.sh

azure-backup:
	deploy/scripts/azure-backup.sh

# Push/refresh the VM-side files (cloud-init runs only on first boot).
azure-bootstrap:
	deploy/scripts/azure-bootstrap.sh

# Render /etc/jarvis/.env from GCP Secret Manager + push the GCP runtime key.
azure-env-push:
	GCP_SA_KEY_PATH=$(GCP_SA_KEY_PATH) deploy/scripts/azure-env-push.sh

# Promote an already-built image (TAG=<sha|tag>), or BUILD=1 to push this checkout.
azure-deploy:
	TAG=$(TAG) BUILD=$(BUILD) ALLOW_DIRTY=$(ALLOW_DIRTY) ALLOW_BRANCH=$(ALLOW_BRANCH) \
	  IMAGE_BASE=$(IMAGE_BASE) deploy/scripts/azure-deploy.sh

# One-time DB move GCP -> Azure (stops GCP production for a consistent copy).
azure-db-migrate:
	KEEP_GCP_RUNNING=$(KEEP_GCP_RUNNING) deploy/scripts/azure-db-migrate.sh

azure-db-restore:
	DATE=$(DATE) LATEST=$(LATEST) deploy/scripts/azure-db-restore.sh

azure-cutover-verify:
	deploy/scripts/azure-cutover-verify.sh

azure-cutover-finalize:
	deploy/scripts/azure-cutover-finalize.sh

azure-rollback:
	deploy/scripts/azure-rollback.sh $(ARGS)
