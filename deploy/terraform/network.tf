# Use the default VPC — we don't need a custom one for a single VM.
data "google_compute_network" "default" {
  name = "default"
}

resource "google_compute_firewall" "jarvis_ingress" {
  name    = "${local.name_prefix}-ingress"
  network = data.google_compute_network.default.self_link

  allow {
    protocol = "tcp"
    ports    = ["80", "443"]
  }

  source_ranges = ["0.0.0.0/0"]
  target_tags   = ["jarvis"]
}

# SSH via IAP tunnel only (no public SSH port open on 0.0.0.0/0).
resource "google_compute_firewall" "jarvis_ssh_iap" {
  name    = "${local.name_prefix}-ssh-iap"
  network = data.google_compute_network.default.self_link

  allow {
    protocol = "tcp"
    ports    = ["22"]
  }

  # IAP's published range for SSH tunneling.
  source_ranges = ["35.235.240.0/20"]
  target_tags   = ["jarvis"]
}

resource "google_compute_address" "jarvis" {
  name   = "${local.name_prefix}-ip"
  region = var.region
}
