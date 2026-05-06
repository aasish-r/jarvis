provider "google" {
  project = var.project_id
  region  = var.region
  zone    = var.zone
}

locals {
  name_prefix = "jarvis"
  labels = {
    app     = "jarvis"
    managed = "terraform"
  }
}
