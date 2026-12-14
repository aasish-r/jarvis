resource "google_artifact_registry_repository" "jarvis" {
  location      = var.region
  repository_id = "jarvis"
  format        = "DOCKER"
  description   = "Jarvis container images"

  # Keep the last 10 versions + the 'latest' tag, delete the rest.
  cleanup_policies {
    id     = "keep-latest"
    action = "KEEP"
    condition {
      tag_state    = "TAGGED"
      tag_prefixes = ["latest"]
    }
  }

  cleanup_policies {
    id     = "keep-recent"
    action = "KEEP"
    most_recent_versions {
      keep_count = 10
    }
  }

  cleanup_policies {
    id     = "delete-old"
    action = "DELETE"
    condition {
      older_than = "2592000s" # 30 days
    }
  }

  labels = local.labels
}

# VM SA pulls images
resource "google_artifact_registry_repository_iam_member" "vm_reader" {
  project    = google_artifact_registry_repository.jarvis.project
  location   = google_artifact_registry_repository.jarvis.location
  repository = google_artifact_registry_repository.jarvis.name
  role       = "roles/artifactregistry.reader"
  member     = "serviceAccount:${google_service_account.jarvis_vm.email}"
}

# CI deletes the image of a commit whose checks failed or were cancelled
# (ci.yml `discard-image`): it never deploys. The project-level writer role
# can push and tag but not delete, so grant repoAdmin on this repository only.
resource "google_artifact_registry_repository_iam_member" "gha_repo_admin" {
  project    = google_artifact_registry_repository.jarvis.project
  location   = google_artifact_registry_repository.jarvis.location
  repository = google_artifact_registry_repository.jarvis.name
  role       = "roles/artifactregistry.repoAdmin"
  member     = "serviceAccount:${google_service_account.github_actions.email}"
}
