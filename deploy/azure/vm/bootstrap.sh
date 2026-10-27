#!/usr/bin/env bash
# Idempotent live-VM installer for the Azure production VM.
#
# Run as root by `make azure-bootstrap` (the file set is streamed from the
# checkout over SSH to /tmp/jarvis-bootstrap first). cloud-init only runs on
# first boot, so this is how unit/script/Caddyfile changes reach a running VM.
#
# It never starts or stops jarvis.service or caddy.service: deploys and the
# cutover own those transitions. It also never touches /mnt/data.
set -euo pipefail

SRC="${1:-/tmp/jarvis-bootstrap}"
cd "$SRC"

install -d -m 0755 \
  /opt/jarvis \
  /etc/jarvis \
  /etc/caddy \
  /etc/docker \
  /etc/logrotate.d \
  /etc/sysctl.d \
  /etc/apt/apt.conf.d \
  /etc/systemd/journald.conf.d \
  /etc/systemd/system/caddy.service.d

# ── application files ─────────────────────────────────────────────────────
install -m 0644 docker-compose.prod.yml /opt/jarvis/docker-compose.prod.yml
install -m 0755 load-env.sh backup.sh mount-data-disk.sh watchdog.sh health.sh prune-images.sh /opt/jarvis/
install -m 0755 duckdns-update.sh /opt/jarvis/duckdns-update.sh
ln -sf /opt/jarvis/health.sh /usr/local/bin/jarvis-health

# Backup target settings are rendered from Terraform by the caller; keep the
# existing file if the caller could not render one (a hand-run bootstrap should
# not silently switch the backup target).
if [[ -s backup.env ]]; then
  install -m 0644 backup.env /etc/jarvis/backup.env
else
  echo "note: no backup.env in payload; keeping existing /etc/jarvis/backup.env"
fi

# ── systemd units ─────────────────────────────────────────────────────────
for unit in \
  jarvis.service \
  jarvis-backup.service jarvis-backup.timer \
  jarvis-watchdog.service jarvis-watchdog.timer \
  jarvis-prune.service jarvis-prune.timer \
  duckdns-update.service duckdns-update.timer; do
  install -m 0644 "$unit" "/etc/systemd/system/$unit"
done
printf '[Service]\nEnvironmentFile=/etc/jarvis/.env\n' > /etc/systemd/system/caddy.service.d/override.conf

# ── config ────────────────────────────────────────────────────────────────
install -m 0644 Caddyfile /etc/caddy/Caddyfile
install -m 0644 caddy.logrotate /etc/logrotate.d/caddy
install -m 0644 daemon.json /etc/docker/daemon.json
install -m 0644 sysctl.conf /etc/sysctl.d/99-jarvis.conf
install -m 0644 journald.conf /etc/systemd/journald.conf.d/99-jarvis.conf
install -m 0644 apt-no-auto-upgrades.conf /etc/apt/apt.conf.d/99-jarvis-no-auto-upgrades

# ── apply ─────────────────────────────────────────────────────────────────
sysctl --system >/dev/null
systemctl daemon-reload
systemctl restart systemd-journald

# The data disk is normally already mounted by cloud-init; re-running is
# idempotent and repairs a VM whose disk was attached later.
if [[ ! -d /mnt/data ]] || ! mountpoint -q /mnt/data; then
  /opt/jarvis/mount-data-disk.sh
fi

systemctl mask --now apt-daily.timer apt-daily-upgrade.timer unattended-upgrades.service 2>/dev/null || true
systemctl mask --now apt-news.service esm-cache.service 2>/dev/null || true

# Enable (not start) the serving units. Enabling jarvis now is what makes a
# reboot after cutover bring production back without operator action.
systemctl enable jarvis.service
systemctl enable caddy.service
systemctl enable --now jarvis-backup.timer jarvis-watchdog.timer jarvis-prune.timer

# Validate the Caddyfile when secrets are available (the template needs
# DUCKDNS_SUBDOMAIN from /etc/jarvis/.env). Never fail the bootstrap on this:
# pre-cutover the file exists but Caddy is intentionally not running.
if [[ -s /etc/jarvis/.env ]]; then
  if ! caddy validate --config /etc/caddy/Caddyfile --envfile /etc/jarvis/.env; then
    echo "!! Caddyfile validation failed; fix deploy/azure/vm/Caddyfile before cutover" >&2
  fi
else
  echo "note: /etc/jarvis/.env not pushed yet; skipped caddy validate (run make azure-env-push)"
fi
# caddy validate runs as root and creates /var/log/caddy/access.log root-owned;
# the service runs as `caddy`, so a root-owned log makes it fail to start.
chown -R caddy:caddy /var/log/caddy 2>/dev/null || true

echo "==> Bootstrap applied. Current state:"
systemctl is-active jarvis.service caddy.service 2>/dev/null || true
systemctl list-timers --no-pager 'jarvis-*' 'duckdns-*' 2>/dev/null || true
