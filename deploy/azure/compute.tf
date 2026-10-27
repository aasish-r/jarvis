# The VM and its two premium disks.
#
# Cloud-init carries the whole first-boot setup (Docker, Caddy, the Azure CLI and
# the GCP Cloud SDK, the data-disk mount, swap, logging limits, apt/unattended
# upgrade freeze, systemd units). It is rendered from the files in
# deploy/azure/vm/ so the live VM and a rebuilt VM get the identical payload.
#
# custom_data is immutable on Azure: if it changed on every repo edit, Terraform
# would want to replace the VM. `ignore_changes = [custom_data]` keeps plans
# clean; after first boot, `make azure-bootstrap` pushes the same files to the
# live VM (cloud-init never reruns on its own).

locals {
  cloud_init = templatefile("${path.module}/vm/cloud-init.yaml", {
    backup_target        = var.backup_target
    gcs_backup_bucket    = var.gcs_backup_bucket
    gcp_project_id       = var.gcp_project_id
    storage_account_name = azurerm_storage_account.backups.name

    compose_file       = file("${path.module}/vm/docker-compose.prod.yml")
    load_env_script    = file("${path.module}/vm/load-env.sh")
    backup_script      = file("${path.module}/vm/backup.sh")
    mount_disk_script  = file("${path.module}/vm/mount-data-disk.sh")
    watchdog_script    = file("${path.module}/vm/watchdog.sh")
    health_script      = file("${path.module}/vm/health.sh")
    prune_script       = file("${path.module}/vm/prune-images.sh")
    jarvis_service     = file("${path.module}/vm/jarvis.service")
    backup_service     = file("${path.module}/vm/jarvis-backup.service")
    backup_timer       = file("${path.module}/vm/jarvis-backup.timer")
    watchdog_service   = file("${path.module}/vm/jarvis-watchdog.service")
    watchdog_timer     = file("${path.module}/vm/jarvis-watchdog.timer")
    prune_service      = file("${path.module}/vm/jarvis-prune.service")
    prune_timer        = file("${path.module}/vm/jarvis-prune.timer")
    caddyfile          = file("${path.module}/vm/Caddyfile")
    caddy_logrotate    = file("${path.module}/vm/caddy.logrotate")
    docker_daemon_json = file("${path.module}/vm/daemon.json")
    sysctl_conf        = file("${path.module}/vm/sysctl.conf")
    journald_conf      = file("${path.module}/vm/journald.conf")
    apt_conf           = file("${path.module}/vm/apt-no-auto-upgrades.conf")

    # DuckDNS updater is identical to the GCP one: same script, same unit, same
    # EnvironmentFile. The timer is installed but NOT enabled at cloud-init time;
    # it is enabled during cutover so the DuckDNS A record cannot flip to Azure
    # before production does (see docs/runbook/production-azure.md).
    duckdns_script  = file("${path.module}/../vm/duckdns-update.sh")
    duckdns_service = file("${path.module}/../vm/duckdns-update.service")
    duckdns_timer   = file("${path.module}/../vm/duckdns-update.timer")
  })
}

resource "azurerm_linux_virtual_machine" "jarvis" {
  name                = "vm-${local.name_prefix}"
  computer_name       = "jarvis-prod"
  location            = azurerm_resource_group.this.location
  resource_group_name = azurerm_resource_group.this.name
  size                = var.vm_size
  tags                = local.tags

  admin_username                  = var.admin_username
  disable_password_authentication = true

  network_interface_ids = [azurerm_network_interface.this.id]

  admin_ssh_key {
    username   = var.admin_username
    public_key = file(pathexpand(var.ssh_public_key_path))
  }

  os_disk {
    caching              = "ReadWrite"
    storage_account_type = "Premium_LRS"
    disk_size_gb         = var.os_disk_size_gb
  }

  # ImageDefault = no Azure-orchestrated guest patching. Combined with the
  # masked apt/unattended-upgrade timers in cloud-init this means package work
  # only happens when the operator runs it (see docs/runbook/production-azure.md
  # "Patching"). The 2026-10 GCP incident began with an apt window during peak
  # use, so no schedule is safer than a convenient one.
  patch_mode = "ImageDefault"

  source_image_reference {
    publisher = "Canonical"
    offer     = "0001-com-ubuntu-server-jammy"
    sku       = "22_04-lts-gen2"
    version   = "latest"
  }

  identity {
    type = "SystemAssigned"
  }

  # Unmanaged boot diagnostics write to our storage account (private; inside the
  # free blob allowance) so a failed first boot is debuggable from the portal.
  boot_diagnostics {
    storage_account_uri = azurerm_storage_account.backups.primary_blob_endpoint
  }

  custom_data = base64encode(local.cloud_init)

  lifecycle {
    # See the header comment: cloud-init is first-boot only. Use
    # `make azure-bootstrap` to update VM-side files on a live machine.
    ignore_changes = [custom_data]
  }
}

# Dedicated data disk: `/mnt/data` holds SQLite and the swapfile. Kept separate
# from the OS disk (and prevent_destroy) so the VM can be rebuilt without data
# loss — the same invariant the GCP data disk gave us.
resource "azurerm_managed_disk" "data" {
  name                 = "disk-${local.name_prefix}-data"
  location             = azurerm_resource_group.this.location
  resource_group_name  = azurerm_resource_group.this.name
  storage_account_type = "Premium_LRS"
  create_option        = "Empty"
  disk_size_gb         = var.data_disk_size_gb
  tags                 = local.tags

  lifecycle {
    prevent_destroy = true
  }
}

resource "azurerm_virtual_machine_data_disk_attachment" "data" {
  managed_disk_id    = azurerm_managed_disk.data.id
  virtual_machine_id = azurerm_linux_virtual_machine.jarvis.id

  # LUN 0 is what the VM-side mount script resolves (/dev/disk/azure/scsi1/lun0)
  # and turns into a UUID-based /etc/fstab entry.
  lun = 0

  # No host write cache: SQLite must not believe a write is durable because the
  # Azure host cached it. Read caching buys little for this workload.
  caching = "None"
}
