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
