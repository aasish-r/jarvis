# Dedicated disk for /data. Separate from boot disk so VM rebuilds don't wipe SQLite.
resource "google_compute_disk" "data" {
  name = "${local.name_prefix}-data"
  type = "pd-standard"
  size = var.data_disk_size_gb
  zone = var.zone

  labels = local.labels

  lifecycle {
    prevent_destroy = true
  }
}

locals {
  cloud_init = templatefile("${path.module}/../vm/cloud-init.yaml", {
    image_url         = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.jarvis.repository_id}/jarvis:latest"
    staging_image_url = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.jarvis.repository_id}/jarvis:staging"
    artifact_registry = "${var.region}-docker.pkg.dev"
    backup_bucket     = google_storage_bucket.backups.name
    caddyfile         = file("${path.module}/../vm/Caddyfile.tmpl")
    compose_file      = file("${path.module}/../vm/docker-compose.prod.yml")
    jarvis_service    = file("${path.module}/../vm/jarvis.service")
    backup_service    = file("${path.module}/../vm/jarvis-backup.service")
    backup_timer      = file("${path.module}/../vm/jarvis-backup.timer")
    duckdns_service   = file("${path.module}/../vm/duckdns-update.service")
    duckdns_timer     = file("${path.module}/../vm/duckdns-update.timer")
    backup_script     = file("${path.module}/../vm/backup.sh")
    load_env_script   = file("${path.module}/../vm/load-env.sh")
    duckdns_script    = file("${path.module}/../vm/duckdns-update.sh")

    # Staging shares this VM as a second docker-compose project (port 8001).
    staging_compose_file    = file("${path.module}/../vm/docker-compose.staging.yml")
    staging_service         = file("${path.module}/../vm/jarvis-staging.service")
    staging_load_env_script = file("${path.module}/../vm/load-env-staging.sh")
  })
}

resource "google_compute_instance" "jarvis" {
  name         = "${local.name_prefix}-vm"
  machine_type = "e2-micro"
  zone         = var.zone
  tags         = ["jarvis"]
  labels       = local.labels

  boot_disk {
    initialize_params {
      # Ubuntu 22.04 LTS ships with cloud-init preinstalled and active.
      # GCE's debian-cloud images do NOT include cloud-init (Debian uses
      # startup-script metadata instead); switching to Ubuntu is the simplest
      # path that keeps our cloud-init-first design working on always-free tier.
      image = "ubuntu-os-cloud/ubuntu-2204-lts"
      size  = 10 # GB; within 30GB free-tier
      type  = "pd-standard"
    }
  }

  attached_disk {
    source      = google_compute_disk.data.self_link
    device_name = "jarvis-data"
    mode        = "READ_WRITE"
  }

  network_interface {
    network = data.google_compute_network.default.self_link
    access_config {
      nat_ip = google_compute_address.jarvis.address
    }
  }

  service_account {
    email  = google_service_account.jarvis_vm.email
    scopes = ["cloud-platform"]
  }

  metadata = {
    user-data              = local.cloud_init
    enable-oslogin         = "TRUE"
    block-project-ssh-keys = "TRUE"
  }

  allow_stopping_for_update = true
}
