# JWT_SECRET — generated inside Terraform; never seen by the human.
resource "random_password" "jwt_secret" {
  length  = 64
  special = false
}

locals {
  secrets = {
    JWT_SECRET          = random_password.jwt_secret.result
    LLM_API_KEY         = var.llm_api_key
    LLM_MODEL           = var.llm_model
    LLM_PLANNING_MODEL  = var.llm_planning_model
    DUCKDNS_TOKEN       = var.duckdns_token
    DUCKDNS_SUBDOMAIN   = var.duckdns_subdomain
    GCS_COMMENTS_BUCKET = google_storage_bucket.comments_attachments.name
    # Phase 8 — Google Calendar read-only OAuth (D-13, D-14).
    # client_id + client_secret come from the prod GCP OAuth client.
    # redirect_uri is a string literal — per D-13, prod always points at
    # jarvis-assist.help/auth/google/callback. Hard-coding here (NOT a tfvar)
    # eliminates Pitfall 6 operator-typo risk at apply time.
    GOOGLE_OAUTH_CLIENT_ID     = var.google_oauth_client_id
    GOOGLE_OAUTH_CLIENT_SECRET = var.google_oauth_client_secret
    GOOGLE_OAUTH_REDIRECT_URI  = "https://jarvis-assist.help/auth/google/callback"
    VAPID_PUBLIC_KEY           = var.vapid_public_key
    VAPID_PRIVATE_KEY          = var.vapid_private_key
    VAPID_SUBJECT              = var.vapid_subject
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
