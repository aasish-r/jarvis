.PHONY: setup dev dev-backend dev-frontend test test-backend test-backend-serial test-frontend lint format db-migrate db-reset docker-build docker-run

# Frontend commands must run on the Node version pinned in .nvmrc (Node 24).
# `make` runs recipes in a fresh non-interactive shell that never sources nvm,
# so resolve it here: source nvm and switch when available, otherwise fall back
# to whatever `node` is on PATH.
NODE = export NVM_DIR="$${NVM_DIR:-$$HOME/.nvm}"; if [ -s "$$NVM_DIR/nvm.sh" ]; then . "$$NVM_DIR/nvm.sh"; nvm use >/dev/null 2>&1; fi;

setup:
	cd backend && python3 -m venv venv && . venv/bin/activate && pip install -e ".[dev]"
	$(NODE) cd frontend && npm install

dev:
	( trap 'kill 0' INT TERM EXIT; $(MAKE) dev-backend & $(MAKE) dev-frontend & wait )

dev-backend:
	cd backend && . venv/bin/activate && uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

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

lint:
	cd backend && . venv/bin/activate && ruff check . && ruff format --check .
	$(NODE) cd frontend && npm run lint && npm run typecheck

format:
	cd backend && . venv/bin/activate && ruff check --fix . && ruff format .
	$(NODE) cd frontend && npm run format

db-migrate:
	cd backend && . venv/bin/activate && alembic upgrade head

db-reset:
	rm -f data/jarvis.db
	mkdir -p data
	$(MAKE) db-migrate

# ─────────────────────────── deploy ────────────────────────────
# Deployment targets.

.PHONY: gcp-bootstrap tf-init tf-plan tf-apply tf-destroy deploy deploy-tag caddy-deploy unit-deploy ssh logs logs-cloud status url db-backup db-restore db-pull secret-set secret-rotate-jwt prune-dry prune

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
	deploy/scripts/deploy.sh

deploy-tag:
	@[ -n "$(TAG)" ] || (echo "Usage: make deploy-tag TAG=<sha>"; exit 1)
	ALLOW_DIRTY=1 ALLOW_BRANCH=1 TAG=$(TAG) deploy/scripts/deploy.sh

# Push deploy/vm/Caddyfile.tmpl to the live VM and reload Caddy gracefully.
# cloud-init only runs on first boot, so Caddyfile changes need this target to take effect.
caddy-deploy:
	gcloud compute scp deploy/vm/Caddyfile.tmpl \
	  $$(cd $(TFDIR) && terraform output -raw vm_name):/tmp/Caddyfile.tmpl \
	  --zone=$$(cd $(TFDIR) && terraform output -raw vm_zone) --tunnel-through-iap
	deploy/scripts/ssh.sh --command='sudo install -m 0644 /tmp/Caddyfile.tmpl /etc/caddy/Caddyfile && sudo caddy validate --config /etc/caddy/Caddyfile --envfile /etc/jarvis/.env && sudo systemctl reload caddy && sudo systemctl status caddy --no-pager | head -20'

# Push deploy/vm/jarvis.service to the live VM and daemon-reload.
# cloud-init only runs on first boot, so unit-file changes need this target to take effect.
unit-deploy:
	gcloud compute scp deploy/vm/jarvis.service \
	  $$(cd $(TFDIR) && terraform output -raw vm_name):/tmp/jarvis.service \
	  --zone=$$(cd $(TFDIR) && terraform output -raw vm_zone) --tunnel-through-iap
	deploy/scripts/ssh.sh --command='sudo install -m 0644 /tmp/jarvis.service /etc/systemd/system/jarvis.service && sudo systemctl daemon-reload && sudo systemctl show jarvis.service -p TimeoutStartUSec -p ExecStartPre -p ExecStart'

ssh:
	deploy/scripts/ssh.sh

logs:
	deploy/scripts/ssh.sh --command='sudo journalctl -u jarvis -f --no-pager'

# Read app container logs from Cloud Logging (no SSH needed).
# Override LINES (default 100) or SINCE (default 1h, e.g. 24h, 7d).
logs-cloud:
	@PROJECT=$$(cd $(TFDIR) && terraform output -raw project_id); \
	gcloud logging read 'logName=~"gcplogs-docker-driver" AND jsonPayload.container.metadata.service="jarvis"' \
	  --project=$$PROJECT --limit=$${LINES:-100} --freshness=$${SINCE:-1h} \
	  --format='value(timestamp,jsonPayload.message)' --order=asc

status:
	deploy/scripts/ssh.sh --command='systemctl status caddy jarvis jarvis-backup.timer duckdns-update.timer --no-pager'

url:
	@cd deploy/terraform && terraform output -raw url && echo

db-backup:
	deploy/scripts/ssh.sh --command='sudo systemctl start jarvis-backup.service && echo OK'

db-restore:
	@[ -n "$(DATE)" ] || (echo "Usage: make db-restore DATE=YYYY-MM-DD"; exit 1)
	DATE=$(DATE) deploy/scripts/db-restore.sh

db-pull:
	deploy/scripts/db-pull.sh

# Show what's on the VM disk: docker usage summary + image list.
prune-dry:
	deploy/scripts/ssh.sh --command='df -h / && echo --- && sudo docker system df && echo --- && sudo docker image ls --format "table {{.Repository}}\t{{.Tag}}\t{{.Size}}\t{{.CreatedSince}}"'

# Reclaim disk by deleting all images not in use by a running container.
# Safe: docker refuses to prune an image that's currently in use.
prune:
	deploy/scripts/ssh.sh --command='sudo docker image prune -af && sudo docker system df && df -h /'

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

# ─────────────────────────── telegram ────────────────────────────

.PHONY: telegram-setup

telegram-setup:
	@set -a; [ -f .env ] && . ./.env; set +a; \
	[ -n "$${TELEGRAM_BOT_TOKEN}" ] || { echo "Error: TELEGRAM_BOT_TOKEN not set (checked shell env and .env)"; exit 1; }; \
	[ -n "$${TELEGRAM_WEBHOOK_SECRET}" ] || { echo "Error: TELEGRAM_WEBHOOK_SECRET not set"; exit 1; }; \
	WEBHOOK_URL=$${WEBHOOK_URL:-"https://jarvis-assist.help/webhook/telegram"}; \
	curl -s -X POST "https://api.telegram.org/bot$${TELEGRAM_BOT_TOKEN}/setWebhook" \
	  -d "url=$${WEBHOOK_URL}" \
	  -d "secret_token=$${TELEGRAM_WEBHOOK_SECRET}" \
	  -d "allowed_updates=[\"message\",\"callback_query\"]" | python3 -m json.tool
