output "vm_name" {
  value = google_compute_instance.jarvis.name
}

output "vm_zone" {
  value = google_compute_instance.jarvis.zone
}

output "vm_public_ip" {
  value = google_compute_address.jarvis.address
}

output "url" {
  value = "https://${var.duckdns_subdomain}.duckdns.org"
}

output "artifact_registry_url" {
  value = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.jarvis.repository_id}"
}

output "backup_bucket" {
  value = google_storage_bucket.backups.name
}

output "project_id" {
  value = var.project_id
}

output "github_actions_sa_email" {
  value = google_service_account.github_actions.email
}

output "wif_provider" {
  value = "projects/${data.google_project.current.number}/locations/global/workloadIdentityPools/${google_iam_workload_identity_pool.github.workload_identity_pool_id}/providers/${google_iam_workload_identity_pool_provider.github.workload_identity_pool_provider_id}"
}

data "google_project" "current" {
  project_id = var.project_id
}
