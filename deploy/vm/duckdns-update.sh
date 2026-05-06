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
