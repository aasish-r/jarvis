# ─────────────── VM runtime service account ──────────────────────
resource "google_service_account" "jarvis_vm" {
  account_id   = "${local.name_prefix}-vm"
  display_name = "Jarvis VM runtime"
}

# Docker's gcplogs driver uses the VM's attached SA to write container stdout/stderr
# to Cloud Logging. Without this role, logs silently stay on the VM.
resource "google_project_iam_member" "vm_log_writer" {
  project = var.project_id
  role    = "roles/logging.logWriter"
  member  = "serviceAccount:${google_service_account.jarvis_vm.email}"
}

# v4 signed URLs need a private key. The VM uses metadata-server credentials
# (no private key locally) so google-cloud-storage falls back to the IAM signBlob
# API — which requires the calling identity to have tokenCreator on the target SA.
# Self-binding: the VM SA signs blobs as itself.
resource "google_service_account_iam_member" "vm_self_token_creator" {
  service_account_id = google_service_account.jarvis_vm.name
  role               = "roles/iam.serviceAccountTokenCreator"
  member             = "serviceAccount:${google_service_account.jarvis_vm.email}"
}

# ─────────────── GitHub Actions service account ──────────────────
resource "google_service_account" "github_actions" {
  account_id   = "${local.name_prefix}-gha"
  display_name = "Jarvis GitHub Actions deploy identity"
}

# GitHub Actions needs: push to Artifact Registry, SSH into VM, read project for gcloud.
resource "google_project_iam_member" "gha_ar_writer" {
  project = var.project_id
  role    = "roles/artifactregistry.writer"
  member  = "serviceAccount:${google_service_account.github_actions.email}"
}

resource "google_project_iam_member" "gha_compute_osadmin" {
  project = var.project_id
  role    = "roles/compute.osAdminLogin"
  member  = "serviceAccount:${google_service_account.github_actions.email}"
}

resource "google_project_iam_member" "gha_iap_tunnel" {
  project = var.project_id
  role    = "roles/iap.tunnelResourceAccessor"
  member  = "serviceAccount:${google_service_account.github_actions.email}"
}

# Allow GHA SA to impersonate itself for gcloud compute ssh
resource "google_service_account_iam_member" "gha_token_creator" {
  service_account_id = google_service_account.github_actions.name
  role               = "roles/iam.serviceAccountTokenCreator"
  member             = "serviceAccount:${google_service_account.github_actions.email}"
}

# gcloud compute ssh into a VM requires actAs on the VM's attached SA,
# because anything the SSH session runs inherits that identity.
resource "google_service_account_iam_member" "gha_acts_as_vm" {
  service_account_id = google_service_account.jarvis_vm.name
  role               = "roles/iam.serviceAccountUser"
  member             = "serviceAccount:${google_service_account.github_actions.email}"
}
