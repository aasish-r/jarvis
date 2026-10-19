resource "google_storage_bucket" "backups" {
  name                        = "${var.project_id}-backups"
  location                    = var.region
  force_destroy               = false
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"

  versioning {
    enabled = true
  }

  lifecycle_rule {
    condition {
      age = 14 # days
    }
    action {
      type = "Delete"
    }
  }

  lifecycle_rule {
    condition {
      num_newer_versions = 14
    }
    action {
      type = "Delete"
    }
  }

  labels = local.labels
}

# VM SA writes backups.
resource "google_storage_bucket_iam_member" "vm_writer" {
  bucket = google_storage_bucket.backups.name
  role   = "roles/storage.objectUser"
  member = "serviceAccount:${google_service_account.jarvis_vm.email}"
}

# Comment image attachments. Browser uploads directly via v4 signed PUT URLs.
# Same access posture as backups (UBLA + public_access_prevention=enforced) — every
# byte in or out goes through a signed URL minted by the backend.
resource "google_storage_bucket" "comments_attachments" {
  name                        = "${var.project_id}-comments"
  location                    = var.region
  force_destroy               = false
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"

  # Browser PUTs from the SPA origin trigger a CORS preflight against
  # storage.googleapis.com. Without this, the signed URL is valid but the
  # browser blocks the upload before the request leaves the page.
  cors {
    origin          = ["https://${var.duckdns_subdomain}.duckdns.org", "https://jarvis-assist.help", "https://staging.jarvis-assist.help", "http://localhost:5173"]
    method          = ["GET", "PUT", "HEAD", "OPTIONS"]
    response_header = ["Content-Type", "Content-Length", "Content-MD5", "x-goog-resumable"]
    max_age_seconds = 3600
  }

  labels = local.labels
}

# VM SA reads/writes/deletes attachment objects. objectAdmin covers list/get/create/delete
# (delete is exercised when a comment with attachments is deleted in service.delete_comment).
resource "google_storage_bucket_iam_member" "vm_comments_attachments" {
  bucket = google_storage_bucket.comments_attachments.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.jarvis_vm.email}"
}
