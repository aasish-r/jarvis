provider "google" {
  project = var.project_id
  region  = var.region
  zone    = var.zone

  # Required for APIs that require a user-supplied billing/quota project
  # (e.g. billingbudgets). Tells the provider to bill API calls to our project
  # instead of the ADC default.
  user_project_override = true
  billing_project       = var.project_id
}

locals {
  name_prefix = "jarvis"
  labels = {
    app     = "jarvis"
    managed = "terraform"
  }
}
