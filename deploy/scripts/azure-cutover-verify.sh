#!/usr/bin/env bash
# Post-DNS-switch verification for the Azure cutover.
#
# Order matters: DNS must already point at the Azure IP before Caddy is allowed
# to request a Let's Encrypt certificate. Starting Caddy earlier would have HTTP-01
# validations hit the old (GCP) IP, and Let's Encrypt's failed-validation limit
# (5 per hostname per hour) could then delay the real issuance after the switch.
#
# What it does:
#   1. waits (up to WAIT_SECONDS) for jarvis-assist.help AND www.jarvis-assist.help
#      to resolve to the Azure public IP on 1.1.1.1 + 8.8.8.8
#   2. validates the Caddyfile, starts/enables caddy
#   3. waits for the Let's Encrypt certificate + https://jarvis-assist.help/api/health
#   4. checks the certificate issuer, the http→https redirect, and the SPA page
#   5. hands the production DuckDNS name to the Azure updater (disables the GCP
#      updater first so the two cannot fight) and verifies it over HTTPS
#
# Nothing is destroyed: the GCP VM keeps running staging and its stopped prod
# units until `make azure-cutover-finalize`, which is the rollback window.
set -euo pipefail
# shellcheck source=./azure-lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/azure-lib.sh"

AZURE_IP="$(azure_tf_output public_ip)"
DOMAIN=jarvis-assist.help
WAIT_SECONDS="${WAIT_SECONDS:-1800}"
CERT_WAIT_SECONDS="${CERT_WAIT_SECONDS:-420}"
DUCKDNS_SWITCH="${DUCKDNS_SWITCH:-1}"

trap 'echo; echo "Verify failed. Caddy logs: make azure-logs UNIT=caddy" >&2' ERR

echo "==> Azure VM: ${AZURE_IP}"
echo "==> [1/5] Waiting for DNS (@ + www) to point at Azure"
echo "    If this hangs, change the GoDaddy A records for @ and www to ${AZURE_IP}"
echo "    and keep the TTL at 600 (lower it a day before cutover to shorten this)."
azure_wait_for_dns "$DOMAIN" "$AZURE_IP" "$WAIT_SECONDS"
azure_wait_for_dns "www.${DOMAIN}" "$AZURE_IP" "$WAIT_SECONDS"

echo "==> [2/5] Starting Caddy (first certificate issuance happens now)"
azure_ssh 'sudo caddy validate --config /etc/caddy/Caddyfile --envfile /etc/jarvis/.env'
azure_ssh 'sudo systemctl enable --now caddy.service && sudo systemctl status caddy.service --no-pager | head -12'

echo "==> [3/5] Waiting for HTTPS (Let's Encrypt HTTP-01)"
if ! azure_wait_for_https "https://$DOMAIN" "$CERT_WAIT_SECONDS"; then
  echo "Caddy did not get a certificate yet. Diagnostics:" >&2
  azure_ssh 'sudo journalctl -u caddy -n 80 --no-pager | grep -iE "certificate|error|obtain|challenge" || sudo journalctl -u caddy -n 40 --no-pager' >&2 || true
  echo "Likely causes: DNS not fully propagated, port 80 blocked, or Caddy started before DNS." >&2
  exit 1
fi

echo "==> [4/5] TLS + page checks"
cert="$(echo | timeout 15 openssl s_client -servername "$DOMAIN" -connect "$DOMAIN:443" 2>/dev/null \
  | openssl x509 -noout -subject -issuer -dates 2>/dev/null || true)"
echo "$cert" | sed 's/^/    /'
if ! grep -qi "Let's Encrypt" <<<"$cert"; then
  echo "!! Certificate issuer is not Let's Encrypt — check /etc/caddy/Caddyfile and Caddy logs." >&2
fi
redirect="$(curl -sS -o /dev/null -D - --max-time 10 "http://$DOMAIN/" 2>/dev/null | tr -d '\r' | awk 'tolower($1)=="location:" {print $2}' | head -1)"
if [[ "$redirect" != "https://$DOMAIN"* ]]; then
  echo "!! http://$DOMAIN did not redirect to https (Location: ${redirect:-none})" >&2
else
  echo "    http -> https redirect ok"
fi
if curl -fsS --max-time 10 "https://$DOMAIN/" | grep -qi 'id="root"'; then
  echo "    SPA index served"
else
  echo "!! https://$DOMAIN/ did not look like the SPA index" >&2
fi
api_health="$(curl -fsS --max-time 10 "https://$DOMAIN/api/health")" && echo "    /api/health: ${api_health}"

if [[ "$DUCKDNS_SWITCH" == "1" ]]; then
  echo "==> [5/5] Production DuckDNS handover (GCP -> Azure)"
  DUCKDNS_SUBDOMAIN="$(azure_ssh "sudo grep -E '^DUCKDNS_SUBDOMAIN=' /etc/jarvis/.env | cut -d= -f2-" | tr -d '\r' | tail -n 1)"
  if [[ -z "$DUCKDNS_SUBDOMAIN" ]]; then
    echo "!! DUCKDNS_SUBDOMAIN missing from /etc/jarvis/.env — skipping DuckDNS handover." >&2
  else
    echo "    hostname: ${DUCKDNS_SUBDOMAIN}.duckdns.org"
    if confirm "Disable the GCP DuckDNS updater and let the Azure VM own ${DUCKDNS_SUBDOMAIN}.duckdns.org?"; then
      gcp_ssh 'sudo systemctl disable --now duckdns-update.timer'
      echo "    GCP duckdns-update.timer disabled"
      azure_ssh 'sudo systemctl enable --now duckdns-update.timer && sudo systemctl start duckdns-update.service'
      echo "    Azure duckdns-update.timer enabled"
      # The updater writes the VM's public IP; wait for the record, then TLS.
      DEADLINE=$((SECONDS + 300))
      while (( SECONDS < DEADLINE )); do
        if [[ "$(dig +short "${DUCKDNS_SUBDOMAIN}.duckdns.org" A @1.1.1.1 2>/dev/null | tr '\n' ' ')" == "$AZURE_IP " ]]; then
          break
        fi
        sleep 5
      done
      if azure_wait_for_https "https://${DUCKDNS_SUBDOMAIN}.duckdns.org" 300; then
        echo "    DuckDNS hostname verified over HTTPS"
      else
        echo "!! DuckDNS hostname did not verify. Re-enable the GCP updater if rolling back:" >&2
        echo "   gcloud compute ssh $(gcp_vm_name) --zone=$(gcp_vm_zone) --tunnel-through-iap --command='sudo systemctl enable --now duckdns-update.timer'" >&2
      fi
    else
      echo "    skipped by operator; GCP updater still owns DuckDNS"
    fi
  fi
fi

cat <<EOF

==> Cutover verification complete.
    https://${DOMAIN}          serves from the Azure VM
    Production data              migrated (see azure-db-migrate output)
    GCP production               still installed but STOPPED — rollback window
    GCP staging                  untouched and still serving staging.${DOMAIN}

Next: make azure-cutover-finalize
  - disables the GCP production units (jarvis.service + prod backup timer + DuckDNS),
    leaves staging alone
  - sets the repository variable PROD_DEPLOY_TARGET=azure so tag deploys go to Azure
See docs/runbook/production-azure.md for the rollback procedure.
EOF
