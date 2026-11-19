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
  description = "LLM provider API key (an Anthropic Console API key for the default model)"
  type        = string
  sensitive   = true
}

variable "llm_model" {
  description = "LiteLLM model identifier"
  type        = string
  default     = "anthropic/claude-haiku-5-5"
}

variable "llm_planning_model" {
  description = "LiteLLM model used for the planning tier (day planner). Empty = falls back to llm_model."
  type        = string
  default     = "anthropic/claude-haiku-5-5"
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

# Phase 8 — Google Calendar read-only OAuth.
# These two values come from the prod OAuth client created in GCP Cloud Console
# (APIs and Services -> Credentials). The redirect_uri is a per-environment
# constant per D-13 and is hard-coded into secrets.tf (NOT a tfvar) — prod is
# https://jarvis-assist.help/auth/google/callback. See deploy/runbooks/gcal-oauth.md
# for the full setup walkthrough and the prod-vs-dev OAuth-client split.
variable "google_oauth_client_id" {
  description = "Google OAuth 2.0 Client ID for the prod web-application client (D-13). Tied to redirect_uri https://jarvis-assist.help/auth/google/callback. See deploy/runbooks/gcal-oauth.md."
  type        = string
  sensitive   = true
}

variable "google_oauth_client_secret" {
  description = "Google OAuth 2.0 Client Secret matching google_oauth_client_id (D-13 — prod client only; dev uses a separate client). Never paste into chat/PR/commit; only into terraform.tfvars (gitignored). See deploy/runbooks/gcal-oauth.md."
  type        = string
  sensitive   = true
}

variable "vapid_public_key" {
  description = "VAPID public key used by Chrome to create web-push subscriptions."
  type        = string
}

variable "vapid_private_key" {
  description = "VAPID private key used by Jarvis to send web-push notifications."
  type        = string
  sensitive   = true
}

variable "vapid_subject" {
  description = "Contact URI included in VAPID claims, for example mailto:ops@example.com."
  type        = string
}
