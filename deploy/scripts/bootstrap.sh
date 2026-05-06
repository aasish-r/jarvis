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
