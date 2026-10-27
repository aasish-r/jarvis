#!/usr/bin/env bash
# Verify — without any GCP credentials — that an image tag in the GAR repository
# can be pulled anonymously, and that the tag actually exists.
#
# Why this exists: the Azure VM holds no GCP identity. Production images keep
# being built and pushed to the private Artifact Registry by the existing CI, so
# the repository must be made anonymously readable once
# (allUsers → roles/artifactregistry.reader). This probe proves both halves
# before a deploy starts, from a laptop or from GitHub Actions.
#
# It talks to the Docker Registry HTTP API the way `docker pull` does: request an
# anonymous pull token, then ask for the manifest. A public repository issues the
# token; a private one returns DENIED. Verified against a known-public AR repo:
#   https://us-docker.pkg.dev/v2/token?scope=repository:cloudrun/container/hello:pull
#
# Usage:
#   IMAGE_BASE=us-central1-docker.pkg.dev/PROJECT/jarvis/jarvis TAG=sha-<full-sha> \
#     deploy/scripts/azure-check-gar-public.sh
#   (or: deploy/scripts/azure-check-gar-public.sh <IMAGE_BASE> <TAG>)
set -euo pipefail

IMAGE_BASE="${1:-${IMAGE_BASE:-}}"
TAG="${2:-${TAG:-}}"

if [[ -z "$IMAGE_BASE" || -z "$TAG" ]]; then
  echo "usage: IMAGE_BASE=<region>-docker.pkg.dev/<project>/<repo>/<image> TAG=<tag> $0" >&2
  exit 2
fi
for cmd in curl jq; do
  command -v "$cmd" >/dev/null 2>&1 || { echo "missing required command: $cmd" >&2; exit 1; }
done

host="${IMAGE_BASE%%/*}"       # e.g. us-central1-docker.pkg.dev
path="${IMAGE_BASE#*/}"        # e.g. project/repo/image
# The registry hostname is "<location>-docker.pkg.dev"; the gcloud --location
# argument is just the location prefix ("us-central1", "europe-west1", ...).
location="${host%%-docker*}"
scope="repository:${path}"

token_url="https://${host}/v2/token?scope=${scope}:pull&service=${host}"
http_code="$(curl -sS --max-time 20 -o /tmp/gar-token.$$ -w '%{http_code}' "$token_url" || true)"
token_json="$(cat /tmp/gar-token.$$ 2>/dev/null || true)"
rm -f /tmp/gar-token.$$
if [[ -z "$http_code" || "$http_code" == "000" || -z "$token_json" ]]; then
  echo "Could not reach https://${host} (network problem?)" >&2
  exit 1
fi

token="$(jq -r '.token // empty' <<<"$token_json" 2>/dev/null || true)"
if [[ -z "$token" ]]; then
  deny_message="$(jq -r '.errors[0].message // empty' <<<"$token_json" 2>/dev/null || true)"
  [[ -n "$deny_message" ]] || deny_message="anonymous pull denied (HTTP ${http_code})"
  cat >&2 <<EOF
Anonymous pull of ${IMAGE_BASE} is denied: ${deny_message}

The Artifact Registry repository is still private. Once, with a GCP account that
can administer the repository:

  gcloud artifacts repositories add-iam-policy-binding jarvis \\
    --location=${location} \\
    --member=allUsers \\
    --role=roles/artifactregistry.reader

That makes every image in the repository publicly pullable (the image contains
the app code and build output, but no secrets — secrets live in Secret Manager
and are pushed to the VM by 'make azure-env-push'). To undo:

  gcloud artifacts repositories remove-iam-policy-binding jarvis \\
    --location=${location} \\
    --member=allUsers \\
    --role=roles/artifactregistry.reader
EOF
  exit 1
fi

manifest_url="https://${host}/v2/${path}/manifests/${TAG}"
code="$(curl -sS --max-time 20 -o /tmp/gar-manifest.$$ -w '%{http_code}' \
  -H "Authorization: Bearer ${token}" \
  -H 'Accept: application/vnd.oci.image.index.v1+json,application/vnd.docker.distribution.manifest.list.v2+json,application/vnd.docker.distribution.manifest.v2+json' \
  "$manifest_url")"
rm -f /tmp/gar-manifest.$$
case "$code" in
  200)
    echo "OK: ${IMAGE_BASE}:${TAG} is anonymously pullable"
    ;;
  404)
    echo "Anonymous pull works, but ${IMAGE_BASE}:${TAG} does not exist." >&2
    echo "The commit must land on main first (CI builds sha-<full-sha> there)." >&2
    exit 1
    ;;
  *)
    echo "Unexpected registry response ${code} for ${manifest_url}" >&2
    exit 1
    ;;
esac
