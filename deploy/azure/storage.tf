# Backup storage: a private Blob container plus a role assignment for the VM's
# system-assigned managed identity.
#
# The default backup target is GCS (see var.backup_target) because the VM already
# needs a GCP service-account key for comment attachments, and keeping backups in
# the existing bucket preserves `make db-pull` / `make db-restore`. This storage
# account is the optional alternative: it costs nothing within the free account's
# 5 GB LRS blob allowance, and it also receives boot diagnostics (small serial
# logs) so a failed first boot can be debugged from the portal.

resource "random_string" "storage_suffix" {
  length  = 6
  upper   = false
  special = false
  numeric = true
}

locals {
  # Storage account names are globally unique, 3-24 chars, lowercase alphanumeric.
  # "jarvis" + "prod" + 6 random chars stays inside the limit.
  storage_account_name = substr(
    lower(replace("st${var.project}${var.environment}${random_string.storage_suffix.result}", "-", "")),
    0,
    24,
  )
}

resource "azurerm_storage_account" "backups" {
  name                     = local.storage_account_name
  resource_group_name      = azurerm_resource_group.this.name
  location                 = azurerm_resource_group.this.location
  account_tier             = "Standard"
  account_replication_type = "LRS"
  account_kind             = "StorageV2"
  min_tls_version          = "TLS1_2"

  # No anonymous blob access anywhere. Shared key access stays enabled because
  # Azure's platform-managed (unmanaged) boot diagnostics writes with the account
  # key; everything this repo does uses the managed identity instead.
  allow_nested_items_to_be_public = false
  shared_access_key_enabled       = true

  tags = local.tags
}

resource "azurerm_storage_container" "backups" {
  name                  = "backups"
  storage_account_name  = azurerm_storage_account.backups.name
  container_access_type = "private"
}

# Lets the VM's managed identity upload/list/delete backups with
# `az storage blob ... --auth-mode login` — no account key on disk.
resource "azurerm_role_assignment" "vm_blob_contributor" {
  scope                = azurerm_storage_account.backups.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = azurerm_linux_virtual_machine.jarvis.identity[0].principal_id
  principal_type       = "ServicePrincipal"
}
